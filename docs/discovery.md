# Network discovery

Network discovery scans an address range for SNMP devices and suggests a device for each one that answers. It is a shortcut for adding many devices by hand. It does not add anything by itself.

Only admins can run a scan. Read [Responsible use](responsible-use.md) before you scan a network.

## What you need

- Admin access: a signed-in browser session, or the admin token (`SNMPEYE_ADMIN_TOKEN`) for scripts.
- The address range to scan.
- The SNMP community strings for the devices (usually SNMP v2c read-only communities). SNMPeye does not guess them.
- Permission to scan that network (see [Responsible use](responsible-use.md)).

## Step by step (web UI)

1. Sign in as admin and open the **Devices** page. The discovery panel is there.
2. **Range.** Enter one of these formats:
   - CIDR: `192.0.2.0/24`. For networks larger than two addresses, the network and broadcast addresses are skipped.
   - Start and end: `192.0.2.10-192.0.2.40`. Both ends are included, and both must be the same IP version.
   - A scan covers at most **1024 addresses**. A larger range is refused with a message; split it into smaller ranges.
3. **Communities.** Enter one community per line, at most **10**. Each address is asked with each community in the order you typed them, and the first one that answers is used. A community can be up to 128 characters, with no spaces or line breaks.
4. **Confirm.** Tick the box to confirm that you are allowed to scan this network. The scan does not start without it.
5. Click **Start scan**. The panel shows progress as `done / total`. A scan runs in the background, and the page keeps updating until it finishes.
6. **Results.** Each device that answered is listed with:
   - **Host**: its IP address.
   - **Name**: suggested from its system name (`sysName`). Only letters, digits, `.`, `_` and `-` are kept, up to 63 characters. If the name is empty or unusable, the name is `device-<ip>`.
   - **Vendor**: named from its sysObjectID (see below).
   - **Profile**: `mikrotik` for RouterOS, `linux-snmpd` if the system description mentions Linux, otherwise `standard-router`.
7. **Add.** Click **Add** on a row. SNMPeye asks for the device name (the suggestion is filled in), then saves the device with the host, profile and the community that answered. This uses the same rules as the normal device form, so the device is polled like any other device. You can change it later on the Devices page.

Nothing is added automatically. A scan only finds devices; you choose which ones to add, one at a time.

## Vendor names

Each SNMP device reports a **sysObjectID**, such as `.1.3.6.1.4.1.14988.1`. The number after `1.3.6.1.4.1.` is the vendor's enterprise number. SNMPeye maps the known numbers to names:

| Enterprise number | Vendor shown |
|---|---|
| 9 | Cisco |
| 2011 | Huawei |
| 2636 | Juniper |
| 8072 | Net-SNMP (Linux) |
| 12356 | Fortinet |
| 14988 | MikroTik |

An enterprise number not in this list is shown as `enterprise <number>`, for example `enterprise 25506`. The name is only a hint. The list is in `snmpeye/discovery.py` (`VENDORS`), and you can add entries there.

## Results

- Results stay in server memory. The server keeps the last 20 scans, and they are lost when the server restarts.
- A result shows the community's position in your list, not the community itself. Communities are never returned by the API.
- The server forgets the communities as soon as the scan ends.
- A device found by discovery is not checked again until you add it.

## Limits and what discovery does not do

- **It does not guess communities.** Common defaults such as `public` are not tried unless you enter them. Devices that use other communities are not found.
- **It does not find devices outside the range you give**, and it does not follow routing or ARP tables.
- **It does not use SNMP v3.** Discovery sends SNMP v2c read queries only.
- **It does not write to devices.** Each query only reads `sysObjectID`, `sysDescr` and `sysName`.
- **Scans are small and short.** At most 1024 addresses, 10 communities, one 1-second timeout per query, and 32 addresses in parallel.
- **Communities are not stored or returned.** They are used for the scan and then dropped. If you add a device, the community is saved with that device, the same as a community typed on the device form.
- **Only admins can scan.** Other users get `401` or `403`.

## Using the API

Scripts can run a scan with the admin token. See [HTTP API: Discovery](api.md#discovery-admin-only).

    curl -X POST https://monitor.example.com/api/v1/discovery \
      -H "Authorization: Bearer $SNMPEYE_ADMIN_TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"range": "192.0.2.0/28", "communities": ["example-ro"], "confirm": true}'

Then poll `GET /api/v1/discovery/<id>` until `"finished": true`. Adding a device is a separate call to `POST /api/v1/devices`, with the community you used.

## Troubleshooting

| Message | What to do |
|---|---|
| `range: at most 1024 addresses per scan` | Split the range into smaller parts. |
| `range: not a valid IP address, CIDR or range` | Check the format, for example `192.0.2.0/24` or `192.0.2.10-192.0.2.40`. |
| `communities: at least one` / `at most 10` | Enter one to ten communities, one per line. |
| `confirm: tick the box ...` | Tick the confirmation box. |
| No devices found | Check the community strings and that the devices allow SNMP from this server. Test one device first with the device form's **Test** button. |
| Add shows an error | Read the message: it names the problem, for example the device name or the form field. Fix it and click Add again. |

## Known limitation

The SNMP tool receives the community as a command-line argument while a probe runs. On a shared server, another local user who can list processes (`ps`) could see the community for a few seconds. Run SNMPeye on a server only its operators can log into, and use SNMP v3 for devices where that matters.
