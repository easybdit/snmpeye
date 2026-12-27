# Responsible use of network scanning

SNMPeye's discovery feature sends SNMP read-only queries to addresses you choose. Use it only in the ways below.

## Rules

1. **Scan only networks you own, or networks you are explicitly authorised to scan in writing.** A verbal OK or a guess is not enough. Keep the written permission with your records.
2. **Do not use discovery to find or access devices you have no right to.** Finding a device is not permission to manage it.
3. **Do not share or publish community strings.** They are passwords for the device. Do not put them in tickets, screenshots, public repositories or chat logs.
4. **Keep scans small and off-peak where possible.** Use the smallest range that covers the devices you need, and scan at quiet hours.
5. **Do not scan customer networks without the customer's agreement.** Get it in writing, and say which ranges and when.
6. **Report misuse.** If you see a scan you did not authorise, or find a device you should not have reached, stop, tell the network owner and the people who run the SNMPeye server, and remove any saved data.

## What discovery does

Discovery is a read-only SNMP query. For each address it asks for the system name, description and sysObjectID, using the communities you supply. It does not change any device settings. Adding a device afterwards is a separate, deliberate step.

## Legal responsibility

Scanning and SNMP access can be restricted by law, by contract and by network policy. The operator of SNMPeye is responsible for complying with the laws of their own country and of the place where the network is, and for the rules their employer or customer sets. This document is practical guidance, not legal advice.

See also: [Network discovery](discovery.md), [SECURITY](../SECURITY.md).
