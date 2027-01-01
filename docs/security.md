# Security

[README](../README.md) · [Using the app](using.md) · [Settings](settings.md) · [How a trailer is chosen](trailer-selection.md) · [Command line and API](cli-and-api.md) · Security · [Upgrading](upgrading.md)

**Login.** Off until you set a password, under Settings → Security or with the `AUTH_PASSWORD` environment variable, which wins while it is set (see [Login](../README.md#login)). Without one, anyone who can reach the port can change settings, start grabs and delete the trailers the app manages. With one, the interface and the API need it; `/health` and the interface's own static files stay open. A login lasts 30 days from the last visit, changing the password ends every other session, and five wrong passwords make that address wait a minute. The saved password and API token are stored as hashes. The app speaks plain HTTP, so the password, token and cookie can be read on the network unless a VPN or an HTTPS reverse proxy carries them. Keep it off the public internet without one.

## Local network

**Require login → Yes, except from the local network** skips the login, for the interface and the API, when all of these hold:

- the visitor's address is private (`10.x`, `172.16-31.x`, `192.168.x`, `169.254.x`, loopback, or their IPv6 equivalents);
- the request has no `Forwarded`, `X-Forwarded-For`, `X-Forwarded-Host`, `X-Forwarded-Proto` or `X-Real-IP` header;
- it uses an IP address, `localhost`, a single-word name, or a name ending in `.local`, `.lan` or `.home.arpa`.

Everyone else still logs in, including Tailscale addresses (`100.64.x`) and your own domain. Anyone who gets in this way can also change the password, so only use it if you trust everything on your network.

It cannot tell visitors apart if something in front of the app replaces their address with a private one and adds none of those headers. That includes a reverse proxy that is not set to send them, a TCP tunnel, and some Docker setups (Docker Desktop, or rootless Docker). If Trailer Park is reachable from the internet that way, choose **Yes**.

## Everything else

**Host names.** A request is refused unless it reaches the app by an expected name (`ALLOWED_HOSTS`, see [Install](../README.md#install)). That stops a web page on another site from pointing its own domain at your server and driving the API through your browser (DNS rebinding). It works with or without the login.

**The config directory is sensitive.** `/config/settings.json` holds your TMDB token, the Discord webhook URL and the Radarr and Sonarr API keys in plain text, readable only by its owner, as the Arrs do with theirs. The app never returns or logs them, but a copy of the directory exposes every key. Keep backups private and never post it in an issue. A key is sent only to the server it was saved for: a redirect to another server is refused.

**Run it unprivileged.** The container runs as root unless you set `user:`. yt-dlp and ffmpeg handle data from the internet, so a flaw in either would get the whole container. Set `user:` to an ID that can write `/config` and your media folders (see [Install](../README.md#install)). The image works the same either way.

**Reporting a vulnerability.** See [SECURITY.md](../SECURITY.md).

Every response carries `Content-Security-Policy` (the interface loads only from its own origin and cannot be put in a frame), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and `X-Frame-Options: DENY`. If you run it behind a reverse proxy, let these headers through.
