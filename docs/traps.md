# SNMP traps

A trap is a message that a device sends by itself, for example when a link goes down. SNMPeye receives SNMP v1 and v2c traps and v2c informs. SNMPv3 traps are not supported.

## Turn it on

    [server]
    database = "/var/lib/snmpeye/snmpeye.db"
    trap_listen = "0.0.0.0:1162"
    trap_community_env = "SNMPEYE_TRAP_COMMUNITY"   # recommended
    trap_notify = ["linkDown", "coldStart"]

Then point the device at the server's address and port 1162. The standard port is 162, but ports below 1024 need extra rights. If a device can send only to port 162, redirect it with a firewall rule on the server:

    sudo iptables -t nat -A PREROUTING -p udp --dport 162 -j REDIRECT --to-ports 1162

**Check:** send a trap from a known device, or from the server itself if it is one of your devices, and look at the **Events** page:

    snmptrap -v2c -c YOUR_COMMUNITY 192.0.2.5:1162 '' 1.3.6.1.6.3.1.1.5.3

## What is kept

The newest 5000 traps are stored in the database: time, address, device name, trap name or OID, and the values. The community is never stored. The six standard traps are shown by name (`coldStart`, `warmStart`, `linkDown`, `linkUp`, `authenticationFailure`, `egpNeighborLoss`), others by OID.

## Security

Traps travel over UDP and the community is readable on the network, so a sender can be forged. For that reason:

- The receiver is off by default.
- Only traps from the addresses of known devices are kept. `trap_accept_unknown = true` changes that.
- At most 50 packets per second are read; more are dropped.
- Allow the port in the firewall only from your management network.

If traps do not arrive, look at `counts` in `GET /api/v1/traps`. It shows how many were accepted, and how many were dropped because of an unknown source, a wrong community, a damaged packet or the rate limit.
