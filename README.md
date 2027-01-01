# Trailer Park

Downloads local trailers for your Radarr and Sonarr titles. It looks each title up on TMDB, picks the best trailer, downloads it from YouTube with yt-dlp, and saves it next to the media in a layout that Silo, Jellyfin, or Plex pick up. Everything is managed from one web interface.

> [!IMPORTANT]
> **Built with AI.** Trailer Park is developed with heavy AI assistance. A human plans the work, reviews the changes and oversees the result, but much of the code and documentation is written by AI. If something looks wrong, please open an issue.

Current release: **v0.13.0** <!-- x-release-please-version -->

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [License](LICENSE)

![The Trailers page: every movie with its trailer file or a Grab button, filters above the list](docs/images/trailers.png)

<details>
<summary>More screenshots</summary>

![The Overview page: total titles, missing trailers, coverage and recent activity](docs/images/overview.png)

![The Settings page: connections to Radarr and Sonarr](docs/images/settings.png)

</details>

## Features

- **Radarr and Sonarr.** Connects to any number of instances. Each title appears once, under **Movies** or **Shows**.
- **Finds what is missing.** A title has a trailer whatever the file is called and wherever it sits, so existing trailers are never grabbed twice.
- **Grabs trailers your way.** One title, a hand-picked selection, every missing title at once, or automatically when new titles arrive. TMDB picks the trailer, scored by keywords you can change ([how](docs/trailer-selection.md)). Or give it a YouTube link.
- **Manages trailer files.** Replace, rename, keep one or delete. It only touches files it recognizes as trailers, never the media itself, and an old trailer is removed only after its replacement downloaded.
- **Optional login** with an API token for scripts and plugins ([Login](#login)).
- **Path mapping**, for when Radarr or Sonarr sees your media at a different path.
- **Stays visible.** Live download logs, a persistent activity log and optional Discord notifications.
- **Keeps yt-dlp current** from inside the app.

## Install

You need Docker with Compose, a free [TMDB](https://www.themoviedb.org/) account, and the API keys of your Radarr and Sonarr. Save this as `docker-compose.yml` and set your media path:

```yaml
services:
  trailer-park:
    image: ghcr.io/geebru/trailer-park:latest
    container_name: trailer-park
    volumes:
      - /path/to/media:/data/media
      - ./config:/config
    ports:
      - "8080:8080"
```

Then start it and open `http://SERVER-IP:8080`:

```bash
docker compose up -d
```

The image is published for `linux/amd64` and `linux/arm64`. Tags are `X.Y.Z`, `X.Y` and `latest` (from 1.0 also `X`). `latest` is the newest release; pin a full version tag (`X.Y.Z`) if you want to choose when to upgrade. To upgrade, run `docker compose pull` and `docker compose up -d` with the same `/config` volume (more in [Upgrading](docs/upgrading.md)).

**Media paths must match.** Trailer Park uses the folder paths your Radarr and Sonarr report, so your media has to be visible inside this container at the same path the Arrs see. If Radarr says `/data/media/movies/Dune (2021)`, mount the same media at `/data/media`. The **Media folder** setting is the top-level folder those paths must sit under (default `/data/media`). If you cannot mount it at the same path, set **Path mapping** on the connection instead: the path the Arr reports, and where the same folder is inside this container.

**Run it as a normal user.** Add `user: "UID:GID"` with the same IDs as the user that owns your media, the one your Radarr and Sonarr run as (`ls -ln` on a media folder shows them). It must be able to write the `trailers` folders in your media and the `/config` volume, and a mismatch fails downloads with `Permission denied`. Do not copy an example ID, not even Unraid's `99:100`, unless that user owns your files. The container runs as root without it, which works but is not recommended ([why](docs/security.md)). If you add `user:` to an install that already ran as root, change the owner of `./config` once, for example `sudo chown -R 1000:1000 config`.

**Host names.** Trailer Park answers requests that reach it as `localhost`, by IP address, by a single-word name such as `gaming-pc`, or by a name ending in `.local`, `.lan` or `.home.arpa`. Any other name gets a `421` that says how to allow it. That includes your own domain, a reverse proxy name and Tailscale names (`*.ts.net`). To allow one, set `ALLOWED_HOSTS` to a comma-separated list (`*.example.com` matches every subdomain) and restart:

```yaml
    environment:
      ALLOWED_HOSTS: "trailers.example.com,*.ts.net"
```

`/health` always answers, so Docker health checks work with any name.

> [!WARNING]
> Login is **off by default**: until you set a password, anyone who can reach the port can change settings and delete the trailers it manages. See [Login](#login).

## Login

Under **Settings → Security**, set **Require login** to **Yes**, enter a password, and Trailer Park asks for it before showing anything or answering the API. It takes effect at once, and the browser you set it in stays logged in. A login lasts 30 days from the last visit. Setting **Require login** back to **No** removes the password and the API token.

- **Yes, except from the local network** lets devices at home straight in, as Radarr and Sonarr can. Read [what counts as local](docs/security.md#local-network) before using it behind a proxy.
- **Scripts and plugins** send an **API token** instead of the password. Generate it on the same page and copy it then, because it is only shown once. It opens the [API](docs/cli-and-api.md#api), not the interface.
- **Forgot the password?** Set the `AUTH_PASSWORD` environment variable and restart. It overrides the saved password while it is set. To choose a new saved one, stop the container, set `auth_password_hash` to `""` in `/config/settings.json`, remove the variable, start it, and set it again in Settings.
- **Prefer to keep it in Compose?** `AUTH_PASSWORD` (and `API_TOKEN`) work on their own, without saving anything in Settings:

```yaml
    environment:
      AUTH_PASSWORD: "choose a long one"
```

The app speaks plain HTTP. Away from home, reach it through a VPN or a reverse proxy with HTTPS, and not straight from the internet.

## First run

1. **Settings → TMDB:** paste your TMDB **API Read Access Token** (the long one, not the short v3 key), press **Test key** to check it, then **Save changes**.
2. **Settings → Connections:** press **Add connection**, choose Radarr or Sonarr, and enter a name, the base URL (for example `http://radarr:7878` or `http://sonarr:8989`) and the API key. **Test and save** checks both first.
3. **Settings → Naming:** make sure **Media folder** is the folder your libraries sit under, and check the **Output preview**.
4. Open **Trailers**, find a title in the Missing view and press **Grab**. Or press **Grab N missing** to do them all.
5. **Settings → Automation:** the default **Sync interval** is 5 minutes, so new imports are grabbed automatically from then on.

## Documentation

- [Using the app](docs/using.md): Overview, Trailers (what counts as a trailer, grabbing, batches, files) and Activity.
- [Settings](docs/settings.md): every section, automatic grabs, the files in `/config` and environment variables.
- [How a trailer is chosen](docs/trailer-selection.md): keyword scoring, fallbacks, and yt-dlp updates and cookies.
- [Command line, script and API](docs/cli-and-api.md)
- [Security](docs/security.md) and [reporting a vulnerability](SECURITY.md)
- [Upgrading](docs/upgrading.md), including from Trailarr Parrk
- [Contributing](CONTRIBUTING.md)

## License

Trailer Park is released under the [MIT License](LICENSE). Third-party material keeps its own license:

- Font Awesome Free icons (`static/ui/js/icons.js`): CC BY 4.0.
- DM Sans and IBM Plex Mono (`static/ui/fonts/`): SIL Open Font License 1.1, with the license files alongside.
- axe-core (`dev/axe/`): MPL-2.0. It is a development tool and is not part of the image.
- The Docker image also contains ffmpeg, deno, yt-dlp, Flask, Waitress and Alpine Linux packages, each under its own license.
