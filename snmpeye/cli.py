"""Command-line entry point: snmpeye {check,serve,agent,version}."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading

from . import __version__, agent, config as cfg, snmp
from .collector import Collector, poll_target


def cmd_check(args: argparse.Namespace) -> int:
    """Poll every target once and print the result. Exit 1 if any target is down."""
    conf = cfg.load(args.config)
    if not snmp.ping_ok():
        print("error: net-snmp tools (snmpget, snmpwalk) not found", file=sys.stderr)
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
    if not snmp.ping_ok():
        print("error: net-snmp tools (snmpget, snmpwalk) not found", file=sys.stderr)
        return 2
    from . import alerts as alert_mod
    from .server import build_server

    from .history import History

    manager = alert_mod.build_manager(conf.alerts, conf.notifiers, os.environ.get)
    from .store import DeviceStore

    history = History(max_points=conf.server.history_points)
    devices = None
    provider = None
    if conf.server.database:
        devices = DeviceStore(conf.server.database, reserved_names={t.name for t in conf.targets})

        def provider():
            # config-file targets first, then the enabled devices from the database
            return list(conf.targets) + devices.targets()
    collector = Collector(conf, history, provider)
    collector.start()
    httpd = build_server(conf, collector, manager, history, devices)
    stop = threading.Event()

    def alert_loop() -> None:
        while not stop.wait(conf.server.interval):
            try:
                manager.evaluate(collector.snapshot(), httpd.store.samples(httpd.stale_after))
            except Exception:  # keep alerting alive whatever happens
                logging.getLogger("snmpeye.alerts").exception("alert cycle failed")

    threading.Thread(target=alert_loop, name="snmpeye-alerts", daemon=True).start()
    host, port = httpd.server_address[:2]
    logging.getLogger("snmpeye").info(
        "listening on %s:%s, %d targets, %d alert rules", host, port, len(conf.targets), len(conf.alerts))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        collector.stop()
        httpd.server_close()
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
