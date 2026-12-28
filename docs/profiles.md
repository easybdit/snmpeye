# Device profiles

A profile is a ready-made list of metrics for a kind of device. Use it instead of writing every OID by hand.

    [[target]]
    name = "edge-router"
    host = "192.0.2.1"
    community_env = "SNMPEYE_COMMUNITY_EDGE"
    profile = "standard-router"

You can add your own `[[target.metric]]` blocks as well. They are added after the profile's metrics.

## Available profiles

List them with:

    python3 -m snmpeye profiles

| Profile | For | Metrics |
|---|---|---|
| `standard-router` | Any router or switch that supports MIB-II and IF-MIB | `sys_uptime_seconds`, `if_in_octets`, `if_out_octets` (64-bit), `if_oper_status`, `if_in_errors`, `if_out_errors` |
| `mikrotik` | MikroTik RouterOS | Everything in `standard-router`, plus `cpu_load_percent` (per core), `memory_total_bytes`, `memory_used_bytes`, `temperature_celsius` (per sensor) |
| `linux-snmpd` | A Linux server running `snmpd` (net-snmp) | `sys_uptime_seconds`, `cpu_load_percent` (per CPU), `load1`, `load5`, `load15`, `memory_total_kb`, `memory_available_kb`, `disk_used_percent` (per disk) |

SNMPeye adds two values itself: `cpu_percent` (average of all cores) and `memory_used_percent`. Use them in graphs and alerts.

The temperature comes from the gauge table of MIKROTIK-MIB and was checked on an RB3011UiAS. A router without that table or without a sensor simply has no temperature. Its other values still work.

The other profiles use only OIDs from published standards: MIB-II (RFC 1213), IF-MIB (RFC 2863), HOST-RESOURCES-MIB (RFC 2790) and the net-snmp UCD-SNMP-MIB.

## What is not in the profiles yet

Vendor-specific OIDs are not in the profiles. This includes OLT and ONU values (signal levels, serial numbers, online state) and vendor CPU or temperature values for Huawei and others.

The reason: a wrong OID gives a wrong number, and nobody notices until much later. A profile is added only after its OIDs were read from a real device and checked.

## Add a vendor profile

1. Capture the device's SNMP tree and keep the output:

       snmpwalk -v2c -c YOUR_COMMUNITY 192.0.2.10 1.3.6.1.4.1.VENDOR > capture-vendor.txt

   Remove community strings, serial numbers of customers, and private addresses before you share the file.
2. Find the values you want in the capture and write the OIDs down. Check each one against the vendor's MIB file.
3. Add the profile to `snmpeye/profiles.py` with a description.
4. Add a test that loads a small config with the profile. If you can, keep a short sanitized capture as a test fixture.
5. Document the profile in this file, with the firmware or software version it was tested on.

Keep a profile to the values that were checked. Leave out guesses.

## Adding a profile by config instead

You do not need to change the code to try a profile for your own network. Put the OIDs in `[[target.metric]]` blocks. Once it is checked on several devices, send a pull request.
