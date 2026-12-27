# Browser tests (optional)

These run the Vue UI in a real headless browser against a fresh SNMPeye server. They need Node.js and Playwright, which are not part of the SNMPeye package.

    cd tests/browser
    npm init -y && npm install playwright && npx playwright install chromium
    bash fresh-server.sh          # starts a test server on port 19860 with an empty database
    node vue-e2e.js               # 14 checks: setup wizard, device, template, agent, host charts, language, sign-out, phone layout

The test server uses a temporary database. Never point these scripts at a production database.
