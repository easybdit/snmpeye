#!/bin/bash
# Start one fresh test server on port 19860 with an empty database (kills only our own test servers).
pkill -u murad -f "snmpeye serve -c" 2>/dev/null; sleep 2
D=$(mktemp -d)
printf '#!/usr/bin/env python3\nprint("12345")\n' > "$D/snmpget"
printf '#!/usr/bin/env python3\nprint("1.3.6.1.2.1.2.2.1.10.1 100")\n' > "$D/snmpwalk"
chmod +x "$D"/snmp*
printf '[server]\nlisten_host = "127.0.0.1"\nlisten_port = 19860\ninterval = 5\ndatabase = "%s/e2e.db"\n' "$D" > "$D/c.toml"
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)" && (SNMPEYE_SNMP_BACKEND=cli PATH="$D:$PATH" PYTHONPATH=. nohup python3 -m snmpeye serve -c "$D/c.toml" > "$D/log" 2>&1 &)
sleep 3
curl -s http://127.0.0.1:19860/api/v1/setup; echo
