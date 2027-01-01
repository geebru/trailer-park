# Upgrading

[README](../README.md) · [Using the app](using.md) · [Settings](settings.md) · [How a trailer is chosen](trailer-selection.md) · [Command line and API](cli-and-api.md) · [Security](security.md) · Upgrading

```bash
docker compose pull
docker compose up -d
```

Keep the same `/config` volume across upgrades. Before a major upgrade, back up `config/settings.json`.

To build from source instead, clone the repository, replace `image:` with `build: .` in your compose file, and use `docker compose up -d --build` (after `git pull` to upgrade).

## Compatibility in 1.x

Upgrading within 1.x does not break a working setup:

- **API:** the endpoints and fields in [Command line and API](cli-and-api.md#api) are not removed or changed. New endpoints, fields and values can be added, so ignore ones you do not know.
- **Settings:** an existing `settings.json` keeps working, and so do the [environment variables](settings.md#files-and-environment), including `RADARR_URL`, `RADARR_API_KEY`, `SONARR_URL` and `SONARR_API_KEY`.
- **Paths and images:** `scripts/trailer-park.sh` stays where it is, and the image tags keep their names: `latest`, `X`, `X.Y` and `X.Y.Z`.

The exception is security: a fix may refuse a setting that turns out to be unsafe, and the release notes will say so. Everything else, such as the look of the interface, log and message wording and the other files in `/config`, can change in any release.

## From an older version

- **From v0.13.x or older:** the filesystem root and Trailer Park's own folders are no longer accepted as **Media folder**. If yours is one of them, set it to the folder your libraries are in.
- **From v0.12.x or older:** naming that could reach media files is refused. With a blank **Trailer folder**, the file name must end in `trailer`, and a season or extras folder cannot be the trailer folder. If you use `scripts/trailer-park.sh`, replace your copy in Radarr or Sonarr and re-enter your settings: updating the image does not update it.
- **From Trailarr Parrk** (the project's former name): your `/config` volume and settings are unchanged. If you use the example compose file, rename the service and container to `trailer-park` and use the image from the [README](../README.md#install). Run `docker compose down` **before** you change the file, so the old `trailarr-parrk` container does not keep port 8080, then `docker compose up -d`. A compose file of your own can keep its old names. If you run the manual script from Radarr or Sonarr, point the connection at `scripts/trailer-park.sh` (it was `trailarr-parrk.sh`). Log lines are now prefixed `[trailer-park]`.
- **From v0.9.x or older:** if you open Trailer Park by your own domain name, a reverse proxy name or a Tailscale name, it now answers `421` until you add that name to `ALLOWED_HOSTS` (see Host names under [Install](../README.md#install)). Opening it by IP address, `localhost` or a short LAN name needs nothing.
- **From v0.7.x:** keep the same `/config` volume. Connections and settings carry over. The old `libraries` list in `settings.json` is ignored, and old bookmarks such as `/library/movies` redirect to `/trailers`. Arr webhooks are gone: if you added one in Radarr or Sonarr, remove it under **Settings → Connect**, or the Arr will log 404 errors.
