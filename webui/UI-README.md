# SNMPeye web UI (built files)

This folder is generated from `webui/` (Vue 3 + Tailwind). Users do not need Node.js: the server serves these files as they are.

- `index.html` and `assets/` are the build output. Do not edit them by hand.
- The server looks for this folder automatically (or set `[server] ui_dir`).
- Languages: English and Bangla. Translations live in `webui/src/locales/`.

## Developers: change the UI

    cd webui
    npm install
    npm run build      # writes the files here

Then commit the changed files in `ui/`. Browser checks with Playwright are optional.

## Adding a language

1. Copy `webui/src/locales/en.json` to `webui/src/locales/<code>.json` and translate the values. Keep the keys and the `{placeholders}`.
2. Add the file to the `tables` object in `webui/src/lib/i18n.js` and the name to `languages`.
3. Run `npm run build`, then `cd .. && PYTHONPATH=. python3 -m unittest tests.test_ui_locales`.
