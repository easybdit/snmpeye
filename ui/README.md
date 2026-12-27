# SNMPeye UI

A static web page for SNMPeye. It has no build step and no dependencies. It reads only the server's JSON API:

- `GET /api/v1/targets`: SNMP devices and their last poll
- `GET /api/v1/agents`: hosts that push metrics
- `GET /api/v1/alerts`: active alerts and recent events

The UI and the server are independent. You can host the UI on another machine. Only the API matters.

## Run

Serve this folder with any static web server:

    cd ui && python3 -m http.server 8080

Open http://localhost:8080. If the API is on another origin, set `apiBase` in `config.js` and allow the origin in your reverse proxy (CORS).

## Same host (recommended)

Put nginx in front of both under one hostname, as in `deploy/nginx/snmpeye.conf` (see [deploy/README.md](../deploy/README.md)). With this layout `apiBase` stays empty.

## Languages

- `locales/en.json` is the source. English is the fallback for any missing key.
- The browser language is used on the first visit. The choice is remembered.
- Times use the visitor's time zone. Numbers and dates use the chosen language's format.

### Adding a language

1. Copy `locales/en.json` to `locales/<code>.json`, for example `locales/fr.json`.
2. Translate the values. Keep the keys and the `{placeholders}` unchanged.
3. Set `"_name"` to the language's own name, for example `"Français"`.
4. Add the code and name to `LANGS` in `i18n.js` and to the `<select>` in `index.html`.
5. Run `python3 -m unittest discover -s tests`. The test checks that all keys match.

## Files

- `index.html`: page layout
- `app.js`: fetches the API and draws the tables
- `i18n.js`: translation helper
- `locales/`: translations
- `config.js`: `apiBase` and refresh interval
- `style.css`: light and dark theme
