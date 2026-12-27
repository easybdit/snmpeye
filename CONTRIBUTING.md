# Contributing to SNMPeye

Thank you for helping. Small, focused pull requests are easiest to review.

## Before you start
- Open an issue first for large changes, so we can agree on the design.
- Keep the server code in the Python standard library. Do not add a pip dependency without a discussion.

## Local setup
    python3 -m unittest discover -s tests -v

UI changes (files in `webui/src/`) also need a rebuild. Node.js is needed for this step only, not to run SNMPeye:

    cd webui && npm install && npm run build

Commit the regenerated files in `ui/` with your change.

## Rules
- Every change needs tests. Use the fake `snmpget`/`snmpwalk` in `tests/` for SNMP code.
- Update `CHANGELOG.md` under "Unreleased".
- User-facing text in the UI goes in `webui/src/locales/en.json`. Add the same key to every other locale.
- Do not commit secrets, real device addresses or customer data. Use documentation addresses (192.0.2.0/24, 198.51.100.0/24).
- Keep commit messages in English and say what changed and why.

## Translations
See [ui/README.md](ui/README.md#adding-a-language). Translations are welcome as separate pull requests.
