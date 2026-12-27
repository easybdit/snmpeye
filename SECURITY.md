# Security policy

## Reporting a vulnerability
Please do not open a public issue for a security problem. Report it privately
through GitHub: the "Security" tab of this repository, then "Report a vulnerability".

We aim to reply within 7 days and to publish a fix with a changelog entry.

## Supported versions
Only the latest released version receives security fixes.

## Notes for operators
- Keep SNMP communities and agent tokens in environment variables or a secrets store, not in the config file.
- Run SNMPeye behind HTTPS and an authentication layer. The API itself has no login. The production layout is described in [deploy/README.md](deploy/README.md).
- Use SNMP v3 with authentication and privacy where the device supports it.

## Responsible use
Network discovery sends SNMP queries to addresses you choose. Scan only networks you own or are authorised in writing to scan, never share community strings, and report misuse. See [docs/responsible-use.md](docs/responsible-use.md).
