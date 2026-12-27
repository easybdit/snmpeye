# SNMPeye UI

A separate, static web page for SNMPeye. It has no build step and no dependencies.
It only reads the server's JSON API:

- `GET /api/v1/targets`: SNMP devices and their last poll
- `GET /api/v1/agents`: hosts that push metrics

The UI and the server are independent. You can run the server without the UI,
or host the UI on another machine. Only the API matters.

## Run

Serve this folder with any static web server, for example:

    cd ui && python3 -m http.server 8080

Then open http://localhost:8080. If the API is on another origin, set `apiBase`
in `config.js` and allow the origin in your reverse proxy (CORS).

## Same host (recommended)

Put nginx in front of both, under one hostname:

    location /        { root /opt/snmpeye-ui; }      # this folder
    location /api/    { proxy_pass http://127.0.0.1:9810; }
    location /metrics { proxy_pass http://127.0.0.1:9810; }

With this layout `apiBase` stays empty.

## Files

- `index.html`: page layout
- `app.js`: fetches the API and draws the tables
- `config.js`: `apiBase` and refresh interval
- `style.css`: light and dark theme
