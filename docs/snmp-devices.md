# SNMP devices

This guide explains how to turn on SNMP on common devices, which OIDs to read, and how to check a value before you add it to SNMPeye.

## Turn on SNMP

### Linux (net-snmp `snmpd`)

    sudo apt install snmpd            # Debian and Ubuntu
    sudo dnf install net-snmp         # Fedora and RHEL

Edit `/etc/snmp/snmpd.conf`:

    # Read-only community, only from your monitoring server
    rocommunity  YOUR_COMMUNITY  192.0.2.10

Restart the service:

    sudo systemctl restart snmpd

Allow the port in the firewall for the monitoring server only.

### MikroTik RouterOS

1. Open **IP → SNMP**. Turn on **Enabled**.
2. Under **Communities**, add a read-only community limited to your monitoring server's address.
3. Keep **Trap** settings off unless you need traps (SNMPeye does not read traps yet).

### Cisco IOS (example)

    snmp-server community YOUR_COMMUNITY RO 10       # ACL 10 allows the monitoring server only

### Other devices

Look for "SNMP" in the device's admin page. Set a **read-only** community, restrict it to the monitoring server, and check the port (usually 161 over UDP).

## Choose a version

| Version | Security | Use when |
|---|---|---|
| v1 | community string, no encryption | Old devices only. |
| v2c | community string, no encryption | Most devices. Restrict by IP and use a read-only community. |
| v3 | user, authentication and encryption | Recommended when the device supports it. |

## Test a value by hand

Before you add an OID, read it with the net-snmp tools:

    # v2c, one value
    snmpget -v2c -c YOUR_COMMUNITY 192.0.2.1 1.3.6.1.2.1.1.3.0

    # v2c, every row under an OID (for example all interfaces)
    snmpwalk -v2c -c YOUR_COMMUNITY 192.0.2.1 1.3.6.1.2.1.2.2.1.10

    # v3 with authentication and privacy
    snmpget -v3 -u monitor -l authPriv -a SHA -A 'auth-pass' -x AES -X 'priv-pass' 192.0.2.1 1.3.6.1.2.1.1.3.0

`snmpget` prints one value. `snmpwalk` prints one line per row. Use `-Oqvte` on `snmpget` to print only the value as a plain number.

## Common OIDs

These are standard MIB-II and HOST-RESOURCES values that most devices support.

| Name | OID | Type | Notes |
|---|---|---|---|
| `sysDescr` | `1.3.6.1.2.1.1.1.0` | text | Device description. Use to check connectivity. |
| `sysUpTime` | `1.3.6.1.2.1.1.3.0` | gauge | TimeTicks (hundredths of a second). Use `scale = 0.01` for seconds. |
| `sysName` | `1.3.6.1.2.1.1.5.0` | text | Device name. |
| `ifDescr` | `1.3.6.1.2.1.2.2.1.2` | text | Interface names. Not numeric, so SNMPeye skips it as a metric. Use it to read the names in `snmpwalk`. |
| `ifOperStatus` | `1.3.6.1.2.1.2.2.1.8` | gauge, walk | 1 = up, 2 = down. |
| `ifInOctets` | `1.3.6.1.2.1.2.2.1.10` | counter, walk | Bytes in (32-bit, wraps on fast links). |
| `ifOutOctets` | `1.3.6.1.2.1.2.2.1.16` | counter, walk | Bytes out (32-bit). |
| `ifHCInOctets` | `1.3.6.1.2.1.31.1.1.1.6` | counter, walk | Bytes in (64-bit). Prefer this on links over 100 Mbit/s. |
| `ifHCOutOctets` | `1.3.6.1.2.1.31.1.1.1.10` | counter, walk | Bytes out (64-bit). |
| CPU load per core | `1.3.6.1.2.1.25.3.3.1.2` | gauge, walk | Percent per processor (HOST-RESOURCES). |

## Example: interfaces and CPU

    [[target]]
    name = "core-router"
    host = "192.0.2.1"
    community_env = "SNMPEYE_COMMUNITY_CORE"

    [[target.metric]]
    name = "sys_uptime_seconds"
    oid = "1.3.6.1.2.1.1.3.0"
    scale = 0.01

    [[target.metric]]
    name = "if_in_octets"
    oid = "1.3.6.1.2.1.31.1.1.1.6"
    type = "counter"
    walk = true
    label = "ifIndex"

    [[target.metric]]
    name = "cpu_load_percent"
    oid = "1.3.6.1.2.1.25.3.3.1.2"
    walk = true
    label = "cpu"

## Counters and rates

`ifInOctets` and similar values are counters. They only go up and then wrap to zero. SNMPeye stores the raw value. Grafana turns it into bytes per second with `rate()`:

    rate(snmpeye_if_in_octets[5m]) * 8      # bits per second

## Troubleshooting SNMP

| Symptom | Likely cause |
|---|---|
| `Timeout` | Wrong address, firewall, SNMP not enabled, or wrong port. |
| `Authentication failure` | Wrong community, or the monitoring server's address is not allowed. |
| `No Such Instance` | The OID does not exist on this device. Check with `snmpwalk`. |
| `Unknown user name` (v3) | User not created on the device, or the name is different. |
