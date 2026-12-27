#!/usr/bin/env bash
# Finish the SNMPeye setup on a server in one run. Run as root from the repository:
#   cd ~/snmpeye-src && sudo deploy/finish-setup.sh
#
# What it does, in order:
#   1. installs or updates the code (deploy/install.sh)
#   2. asks you for the admin token (typed hidden, never printed) and stores it in /etc/snmpeye/env
#   3. turns on the device database in /etc/snmpeye/snmpeye.toml (only if not already on)
#   4. restarts SNMPeye and checks the local API
# Safe to run again. Nothing secret is printed.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="${ENV_FILE:-/etc/snmpeye/env}"
TOML_FILE="${TOML_FILE:-/etc/snmpeye/snmpeye.toml}"
DB_PATH="${DB_PATH:-/var/lib/snmpeye/snmpeye.db}"
API="${API:-http://127.0.0.1:9810}"
TOKEN_VAR="SNMPEYE_ADMIN_TOKEN"

say()  { printf '\n==> %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "run with sudo: sudo deploy/finish-setup.sh"

# ---------------------------------------------------------------- 1. code and service
say "1/4 Installing the code"
"$REPO_DIR/deploy/install.sh"

# ---------------------------------------------------------------- 2. admin token (optional)
say "2/4 Admin token (optional)"
mkdir -p "$(dirname "$ENV_FILE")"
touch "$ENV_FILE"
if grep -q "^${TOKEN_VAR}=.\+" "$ENV_FILE"; then
  echo "Admin token already set in $ENV_FILE. Keeping it."
else
  echo "The admin token is only for scripts and the API. The web wizard creates the admin password."
  echo "Press Enter to skip, or type a token (at least 16 characters, typing is hidden)."
  read -r -s -p "Admin token (Enter to skip): " token; echo
  if [ -z "$token" ]; then
    echo "Skipped. You can set it later in $ENV_FILE."
  else
    read -r -s -p "Type it again: " token2; echo
    [ "$token" = "$token2" ] || fail "the two entries do not match"
    [ "${#token}" -ge 16 ] || fail "token must be at least 16 characters"
    case "$token" in *[[:space:]]*) fail "token must not contain spaces";; esac
    tmp="$(mktemp)"
    grep -v "^${TOKEN_VAR}=" "$ENV_FILE" > "$tmp" || true
    printf '%s=%s\n' "$TOKEN_VAR" "$token" >> "$tmp"
    install -m 0640 -o root -g snmpeye "$tmp" "$ENV_FILE"
    rm -f "$tmp"
    echo "Saved to $ENV_FILE (mode 0640, group snmpeye)."
  fi
  unset token token2
fi
chown root:snmpeye "$ENV_FILE"
chmod 0640 "$ENV_FILE"

# ---------------------------------------------------------------- 3. database
say "3/4 Device database"
[ -f "$TOML_FILE" ] || fail "missing $TOML_FILE (run deploy/install.sh first)"
if grep -qE '^[[:space:]]*database[[:space:]]*=' "$TOML_FILE"; then
  echo "Database already configured in $TOML_FILE. Keeping it."
else
  if ! grep -q '^\[server\]' "$TOML_FILE"; then
    fail "no [server] section in $TOML_FILE"
  fi
  tmp="$(mktemp)"
  awk -v line="database = \"$DB_PATH\"" '{ print } /^\[server\][[:space:]]*$/ && !done { print line; done=1 }' "$TOML_FILE" > "$tmp"
  install -m 0644 "$tmp" "$TOML_FILE"
  rm -f "$tmp"
  echo "Added: database = \"$DB_PATH\""
fi

# ---------------------------------------------------------------- 4. restart and check
say "4/4 Restarting and checking"
systemctl daemon-reload
systemctl restart snmpeye
sleep 3
if ! systemctl is-active --quiet snmpeye; then
  systemctl status snmpeye --no-pager | head -15 || true
  fail "snmpeye did not start. The lines above and: journalctl -u snmpeye -n 30"
fi
echo "snmpeye is running."

if command -v curl >/dev/null 2>&1; then
  status_json="$(curl -fsS -m 10 "$API/api/v1/status" || true)"
  [ -n "$status_json" ] || fail "the local API did not answer at $API"
  printf '%s\n' "$status_json" | python3 - <<'PY'
import json, sys
d = json.load(sys.stdin)
print("version:", d.get("version"), "| devices:", d.get("targets"), "| up:", d.get("targets_up"))
marks = {True: "OK  ", False: "FAIL", None: "--  "}
for c in d.get("checks", []):
    print("  [" + marks[c.get("ok")] + "] " + c.get("id", "") + ": " + c.get("detail", ""))
PY
fi

cat <<MSG

Done. Next, in the browser:
  1. Open https://snmpeye.easyiterp.com/ and log in with your site login.
  2. Check the System check card at the top of the overview.
  3. Devices -> Enter admin token (the one you just typed) -> Add device.
MSG
