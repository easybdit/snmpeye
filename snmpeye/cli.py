"""Command-line entry point: snmpeye {check,serve,agent,version}."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time

from . import __version__, agent, config as cfg, snmp
from .collector import Collector, poll_target


def cmd_check(args: argparse.Namespace) -> int:
    """Poll every target once and print the result. Exit 1 if any target is down."""
    conf = cfg.load(args.config)
    if snmp.tools_missing([t.snmp for t in conf.targets]):
        print("error: SNMPv3 devices need the net-snmp tools (snmpget, snmpwalk), which are not installed", file=sys.stderr)
        return 2
    down = 0
    for target in conf.targets:
        result = poll_target(target)
        if result.up:
            print(f"[ok]   {target.name} ({target.snmp.host}): {len(result.samples)} samples")
            for s in result.samples:
                labels = ",".join(f'{k}="{v}"' for k, v in s.labels)
                print(f"       {s.metric}{{{labels}}} = {s.value}")
        else:
            down += 1
            print(f"[down] {target.name} ({target.snmp.host}): {result.error}")
    return 1 if down else 0


def cmd_serve(args: argparse.Namespace) -> int:
    conf = cfg.load(args.config)
    if snmp.tools_missing([t.snmp for t in conf.targets]):
        print("error: SNMPv3 devices need the net-snmp tools (snmpget, snmpwalk), which are not installed", file=sys.stderr)
        return 2
    from . import alerts as alert_mod
    from .server import build_server

    from .history import History

    try:
        manager = alert_mod.build_manager(conf.alerts, conf.notifiers, os.environ.get)
    except (ValueError, KeyError) as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    from .store import DeviceStore, StoreError

    history = History(max_points=conf.server.history_points)
    devices = None
    provider = None
    if conf.server.database:
        try:
            devices = DeviceStore(conf.server.database, reserved_names={t.name for t in conf.targets})
        except StoreError as exc:
            print(f"database error: {exc}", file=sys.stderr)
            return 2

        def provider():
            # config-file targets first, then the enabled devices from the database
            return list(conf.targets) + devices.targets()
    maintenance = None
    count_samples = None
    if devices is not None:
        from . import sla
        from .maintenance import Maintenance

        maintenance = Maintenance(devices)
        manager.in_maintenance = maintenance.active

        def count_samples(results):
            now = time.time()
            devices.record_availability(
                sla.day_of(now), {r.name: r.up for r in results if not maintenance.active(r.name, now)},
                oldest_day=sla.first_day(now, devices.AVAILABILITY_KEEP_DAYS))
    collector = Collector(conf, history, provider, on_results=count_samples)
    httpd = build_server(conf, collector, manager, history, devices, maintenance=maintenance)
    if conf.server.trap_listen:
        from .traps import TrapReceiver

        try:
            httpd.traps = TrapReceiver(
                *cfg.parse_listen(conf.server.trap_listen), devices, lambda: {t.name: t.snmp.host for t in provider()},
                community=conf.server.trap_community, accept_unknown=conf.server.trap_accept_unknown,
                notify=lambda source, trap: manager.notify_trap(source, trap.name, trap.detail()),
                notify_names=conf.server.trap_notify)
        except OSError as exc:
            print(f"error: cannot listen for traps on {conf.server.trap_listen}: {exc}", file=sys.stderr)
            httpd.server_close()
            return 2
        httpd.traps.start()
    collector.start()
    stop = threading.Event()

    def alert_loop() -> None:
        while not stop.wait(conf.server.interval):
            try:
                manager.evaluate(collector.snapshot(), httpd.store.samples(httpd.stale_after))
            except Exception:  # keep alerting alive whatever happens
                logging.getLogger("snmpeye.alerts").exception("alert cycle failed")

    threading.Thread(target=alert_loop, name="snmpeye-alerts", daemon=True).start()
    # LLDP neighbours for the topology map: walked every 5 minutes, off the request path.
    from .topology_cache import run_loop as topology_loop

    def provider_targets():
        return list(provider()) if provider is not None else list(conf.targets)

    threading.Thread(target=topology_loop, args=(stop, httpd.topology, provider_targets, 300.0),
                     name="snmpeye-topology", daemon=True).start()
    host, port = httpd.server_address[:2]
    logging.getLogger("snmpeye").info(
        "listening on %s:%s, %d targets, %d alert rules", host, port, len(conf.targets), len(conf.alerts))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        if httpd.traps is not None:
            httpd.traps.stop()
        collector.stop()
        httpd.server_close()
    return 0


INIT_TEMPLATE = """# SNMPeye configuration, created by "snmpeye init".
# Secrets are never written here. Keep them in environment variables or in /etc/snmpeye/env.

[server]
listen_host = "127.0.0.1"    # use 0.0.0.0 only behind a firewall or reverse proxy
listen_port = 9810
interval = 60                # seconds between polls
database = "{database}"      # devices, admin password and agents are stored here
admin_token_env = "SNMPEYE_ADMIN_TOKEN"   # optional, for scripts

# Devices can be added in the web UI (Devices page). Add more here if you like:
#
# [[target]]
# name = "core-router"
# host = "192.0.2.1"
# community_env = "SNMPEYE_COMMUNITY_CORE"
# profile = "standard-router"
"""


def cmd_init(args: argparse.Namespace) -> int:
    """Write a starter configuration. Refuses to overwrite an existing file unless --force is given."""
    import os as _os
    if _os.path.exists(args.output) and not args.force:
        print(f"error: {args.output} already exists (use --force to replace it)", file=sys.stderr)
        return 1
    database = _os.path.abspath(args.database)
    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(INIT_TEMPLATE.format(database=database))
    _os.chmod(args.output, 0o640)
    print(f"Wrote {args.output}")
    print("Next steps:")
    print(f"  1. snmpeye serve -c {args.output}")
    print("  2. Open http://127.0.0.1:9810/ and create the admin password in the setup wizard.")
    print("  3. Add devices and host agents on the Devices page.")
    return 0


def cmd_reset_admin(args: argparse.Namespace) -> int:
    """Set a new admin password from the server terminal. Ends every existing sign-in."""
    import getpass


    from . import auth as authmod
    from .store import DeviceStore

    conf = cfg.load(args.config)
    if not conf.server.database:
        print("error: [server] database is not set in the config file", file=sys.stderr)
        return 2
    password = getpass.getpass("New admin password: ")
    confirm = getpass.getpass("Type it again: ")
    problem = authmod.check_new_password(password, confirm)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    store = DeviceStore(conf.server.database)
    try:
        store.set_setting("admin_password_hash", authmod.hash_password(password))
        code = authmod.generate_recovery_code()
        store.set_setting("recovery_hash", authmod.hash_password(authmod.normalize_recovery_code(code)))
        store.set_setting("password_changed_at", repr(time.time()))
    finally:
        store.close()
    print("Admin password changed. Every existing sign-in has ended.")
    print("New recovery code (shown once, save it now):")
    print("  " + code)
    return 0


def cmd_profiles(args: argparse.Namespace) -> int:
    from . import profiles

    for name in profiles.names():
        entry = profiles.PROFILES[name]
        print(f"{name}\n    {entry['description']}")
        for m in entry["metrics"]:
            print(f"    - {m['name']}  {m['oid']}" + ("  (walk)" if m.get("walk") else ""))
    return 0


def cmd_agent(args: argparse.Namespace) -> int:
    token = os.environ.get(args.token_env, "")
    if not token:
        print(f"error: set the token in environment variable {args.token_env}", file=sys.stderr)
        return 2
    try:
        agent.run(args.server, token, args.interval, once=args.once)
    except KeyboardInterrupt:
        pass
    except Exception as exc:  # report a clean error for --once
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="snmpeye", description="SNMP + agent monitoring")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", help="poll all targets once and print results")
    p.add_argument("-c", "--config", required=True)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("serve", help="run the collector and HTTP server")
    p.add_argument("-c", "--config", required=True)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("init", help="write a starter configuration file")
    p.add_argument("-o", "--output", default="snmpeye.toml")
    p.add_argument("--database", default="snmpeye.db", help="SQLite file for devices and settings")
    p.add_argument("--force", action="store_true", help="replace the file if it exists")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("reset-admin", help="set a new admin password (run on the server)")
    p.add_argument("-c", "--config", required=True)
    p.set_defaults(func=cmd_reset_admin)

    p = sub.add_parser("profiles", help="list ready-made device profiles")
    p.set_defaults(func=cmd_profiles)

    p = sub.add_parser("agent", help="push host metrics to a server")
    p.add_argument("--server", required=True, help="e.g. https://monitor.example.com")
    p.add_argument("--token-env", default="SNMPEYE_AGENT_TOKEN")
    p.add_argument("--interval", type=int, default=60)
    p.add_argument("--once", action="store_true", help="send one sample and exit")
    p.set_defaults(func=cmd_agent)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return args.func(args)
    except cfg.ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
