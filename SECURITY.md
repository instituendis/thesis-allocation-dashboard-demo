# Security policy

## Reporting a vulnerability

Do not open a public issue for a vulnerability. Use GitHub's private
vulnerability reporting: the "Report a vulnerability" button under this
repository's Security tab. Include reproduction steps and, where possible, a
minimal failing input. Use synthetic data only, never real personal data.

Only the latest version receives security fixes.

## What the app does with data

| Topic | Behaviour |
|---|---|
| Storage | The app keeps sessions in the memory of its server process and writes no database. Temporary files made while reading an upload, solving or building a workbook are removed afterwards. |
| Session snapshots | The user downloads a snapshot and can upload it again to restore a session. The server keeps no copy. |
| Spreadsheet and CSV exports | Text cells that start with `=`, `+`, `-` or `@` are neutralised before export (CWE-1236), so a spreadsheet does not run them as formulas. |
| Web requests | Streamlit's XSRF protection stays on (`--server.enableXsrfProtection=true` in the container command). |
| Network | The container listens on all interfaces inside the container. Publish its port on `127.0.0.1` only. |
| Data | The demo holds fictional data only. |
