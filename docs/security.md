# Security

[README](../README.md) · [Using the app](using.md) · [Settings](settings.md) · [How a trailer is chosen](trailer-selection.md) · [Command line and API](cli-and-api.md) · Security · [Upgrading](upgrading.md)

**Login.** Off unless you set the `AUTH_PASSWORD` environment variable (see [Install](../README.md#install)). Without it, anyone who can reach the port can change settings, start grabs and delete the trailers the app manages. With it, the interface and the API need the password; `/health` and the interface's own static files stay open. A login lasts 30 days from the last visit, changing the password ends every session, and five wrong passwords make that address wait a minute. The app speaks plain HTTP, so the password and cookie can be read on the network unless a VPN or an HTTPS reverse proxy carries them. Keep it off the public internet without one.

**Host names.** A request is refused unless it reaches the app by an expected name (`ALLOWED_HOSTS`, see [Install](../README.md#install)). That stops a web page on another site from pointing its own domain at your server and driving the API through your browser (DNS rebinding). It works with or without the login.

**The config directory is sensitive.** `/config/settings.json` holds your TMDB token, the Discord webhook URL and the Radarr and Sonarr API keys in plain text, readable only by its owner, as the Arrs do with theirs. The app never returns or logs them, but a copy of the directory exposes every key. Keep backups private and never post it in an issue.

**Run it unprivileged.** The container runs as root unless you set `user:`. yt-dlp and ffmpeg handle data from the internet, so a flaw in either would get the whole container. Set `user:` to an ID that can write `/config` and your media folders (see [Install](../README.md#install)). The image works the same either way.

**Reporting a vulnerability.** See [SECURITY.md](../SECURITY.md).

Every response carries `Content-Security-Policy` (the interface loads only from its own origin and cannot be put in a frame), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and `X-Frame-Options: DENY`. If you run it behind a reverse proxy, let these headers through.
