# Command line, script and API

[README](../README.md) · [Using the app](using.md) · [Settings](settings.md) · [How a trailer is chosen](trailer-selection.md) · Command line and API · [Security](security.md) · [Upgrading](upgrading.md)

## Command line and script

The CLI runs as a separate short-lived process inside the running container. It reads `/config/settings.json` on its own, and shares the download limit with the app:

```bash
docker exec trailer-park python /app/app.py \
  --yt-id dUKFnBqlVSI \
  --title "Parasite" \
  --year 2019 \
  --output "/data/media/movies/Parasite (2019)" \
  --dry-run
```

Use `--tmdb-id 496243 --type movie` (or `--type tv`) instead of `--yt-id` to let TMDB choose. Drop `--dry-run` to download. `--output` defaults to the media folder.

`scripts/trailer-park.sh` is a standalone alternative that runs inside the Radarr or Sonarr container as a custom script (Settings → Connect → Custom Script; Radarr events On Import and On Upgrade, Sonarr event On Series Add). It has its own settings at the top of the file and does not use the web interface. It needs `yt-dlp`, `python3`, `ffmpeg`, `jq` and `curl` in that container; `scripts/99-install_dependencies.sh` installs them when run at container start. After a successful download it removes other videos in its trailer folder whose names end in `trailer`; with `TRAILER_FOLDER` empty it removes nothing.

## API

The interface is a client of a JSON API under `/api`. The endpoints and fields on this page stay [compatible for all of 1.x](upgrading.md#compatibility-in-1x).

Once a [password is set](../README.md#login), `/api` answers `401` (`unauthorized`) without a login, unless the request comes from the [local network](security.md#local-network) and that is allowed. For scripts, generate a token under **Settings → Security** (or set `API_TOKEN` to a long random value) and send it as a header (`/health` needs neither):

```bash
curl -H "Authorization: Bearer $API_TOKEN" http://SERVER-IP:8080/api/overview
```

### Conventions

- Every `POST` and `PUT` needs `Content-Type: application/json` and a JSON object as its body (`{}` when there is nothing to send), otherwise 415. A body may be at most 2 MiB (413).
- Errors look like `{"error": {"code": "...", "message": "..."}}`. Rely on the status and `code`; the wording of `message` can change. A bad value is `400`, an unknown title or job `404`, and something that cannot happen right now `409`. A host name that is not [allowed](../README.md#install) is `421`.
- Long actions return 202 and run in the background. Poll the job or the batch.
- A title is addressed as `<connection_id>/<item_id>`; `<item>` below means `/api/items/<connection_id>/<item_id>`.
- Times are ISO 8601 in UTC. Sizes are bytes.
- Secrets (the TMDB token, the Discord webhook, Arr API keys, the password) are never returned, only whether they are configured.

### Health

`GET /health` returns `status` (`ok`), `version` and `yt_dlp` (the yt-dlp version in use).

### Titles

`GET /api/items` lists titles. All query parameters are optional:

| Parameter | Values |
|---|---|
| `type` | `movie`, `series` |
| `connection` | a connection ID |
| `root` | a root folder, as listed in `filters.roots` |
| `q` | part of a title |
| `status` | `missing` (leaves out ignored titles), `present` |
| `tag` | `name_differs`, `multiple` |
| `sort`, `order` | `title` (default) or `year`; `asc` (default) or `desc` |
| `page`, `per_page` | from 1; 10, 25 (default), 50, 100 or 250 |

It returns:

- `items`: the [title objects](#title-object) for this page.
- `page`, `per_page`, `total`.
- `counts`: `missing`, `present`, `name_differs`, `multiple`, `skipped_unmonitored`. They follow `type`, `connection` and `root` only.
- `scan`: `state` (`scanning` or `ready`), `done`, `total`.
- `errors`: connections that could not be read, each `connection_id` and `message`.
- `filters`: `connections` (`id`, `name`, `type`) and `roots`.

`GET <item>` returns one title object, freshly scanned, plus `files`: each `path` (relative to the title's folder), `size`, `matches` (the name follows your naming), `rename_to` (the path Rename would give it, or `null` when some file already has that name) and `metadata`. `metadata` is `null` for a file Trailer Park did not download, otherwise `youtube_id`, `name`, `score`, `source`, `downloaded_at`, `language`.

`POST /api/library/refresh` (optional `connection`) rescans, and returns 202 `{"ok": true}`.

#### Title object

| Field | Meaning |
|---|---|
| `key` | `<connection_id>:<id>` |
| `connection_id`, `connection_name` | the connection it comes from |
| `type` | `movie` or `series` |
| `id` | the Radarr or Sonarr ID |
| `title`, `year` | |
| `root_folder`, `folder` | as the container sees them |
| `presence` | `missing` or `present` |
| `name_differs` | a trailer exists under another name |
| `file_count`, `total_size`, `primary_file` | the trailer files; `primary_file` is `null` when there are none |
| `ignored` | you chose to [ignore](using.md) it |
| `language` | the TMDB language tag of `primary_file`, or `null` when unknown (not downloaded by Trailer Park, Manual, YouTube search) |
| `language_match` | `true` or `false` against your preferred language; `null` without one, or when it cannot be told |

### Grab and replace

| Request | Body |
|---|---|
| `POST <item>/grab` | `{}` to grab, `{"replace": true}` to replace |
| `POST <item>/force` | `{"video": "..."}`, a YouTube link or ID |

Both return 202 `{"job": ...}`. Only one job can be active per title: 409 `job_active`, with the running job in `error.job`.

### Jobs

| Request | Returns |
|---|---|
| `GET /api/jobs` | `{"jobs": [...]}`, newest first; `?active=1` for queued and running only |
| `GET /api/jobs/<id>?after=<seq>` | the job, plus `lines` after `seq` (each `seq`, `ts`, `stream`, `level` (`info`, `warning` or `error`), `text`) and `truncated` (older lines were dropped) |
| `POST /api/jobs/<id>/cancel` | 202 `{"job": ...}`, or 409 `not_active` |

A job has `id`, `kind` (`grab`, `replace`, `force`), `item_key`, `connection_id`, `item_id`, `title` (with the year), `status` (`queued`, `running`, `succeeded`, `failed`, `cancelled`), `progress` (0 to 100, or `null`), `result`, `batch_id`, `created_at`, `started_at`, `finished_at`, `cancel_requested` and `last_seq`. `result` is `null` until the job ends, then has `outcome` (such as `downloaded`, `exists` or `cancelled`), with `saved_to` and `trailer` for a download and `message` for a failure.

Jobs are kept in memory: they are gone after a restart, and finished ones expire (404).

### Batches

| Request | Body and result |
|---|---|
| `POST /api/batches` | `{"connection"?, "type"?}` grabs every missing title in that scope. `{"items": [{"connection", "id", "replace"?}]}` takes a selection: missing titles are grabbed, titles with a trailer only when `replace` is true. Returns 202 `{"batch": ...}` |
| `GET /api/batches/current` | `{"batch": ...}`: the running or last batch, or `null` |
| `POST /api/batches/current/cancel` | 202 `{"batch": ...}`, or 409 `not_active` |

One batch runs at a time (409 `batch_active`). Other refusals: 409 `nothing_to_do` or `scanning`.

A batch has `id`, `scope`, `status` (`running`, `finished`, `cancelled`), `total`, `done`, `succeeded`, `failed`, `cancelled`, `cancel_requested`, `active` (each `job_id`, `title`, `progress`), `last_error`, `created_at` and `finished_at`.

### Files

| Request | Body | Does |
|---|---|---|
| `POST <item>/files/rename` | `{"path"}` | renames that trailer to your naming |
| `POST <item>/files/keep` | `{"path"}` | deletes the other trailers |
| `POST <item>/files/delete` | `{"path"}` | deletes that trailer |
| `POST /api/items/rename-all` | `{"type"?, "connection"?, "dry_run"?}` | renames every single trailer whose name differs |

`path` is one from the title's `files`, and only trailers can be changed. The first three return the title with its `files`. `rename-all` returns `renamed` and `skipped`, or with `"dry_run": true`, `ready` and `blocked`. Each entry has `connection_id`, `id`, `title`, `year`, and `from` and `to` when a new name was worked out; skipped and blocked ones have `reason`.

### Ignored titles

| Request | Body and result |
|---|---|
| `POST <item>/ignore` | `{"ignored": true}` or `false`; returns `ok`, `ignored`. Only a missing title can be ignored (409 `not_missing`) |
| `GET /api/ignored` | `{"items": [...]}`, each `connection_id`, `connection_name`, `type`, `id`, `title`, `year`, `ignored_at` |

### Sync, overview and activity

`POST /api/watcher/run` starts a sync and returns 202 `{"ok": true}`, or 409 `watcher_busy`.

`GET /api/overview` returns:

- `totals`: `all`, `movies`, `series`, `missing`, `ignored`, `present`, `coverage` (percent, or `null`), `name_differs`, `multiple`.
- `scan` and `errors`, as for `/api/items`.
- `watcher`: `enabled`, `syncing`, `interval_minutes`, `last_run_at`, `next_run_at`, `last_error`.
- `connections`: each `id`, `name`, `type`, `url`, `online` (`null` until checked), `checked_at`, `error`.
- `activity`: the latest 8 [activity entries](#activity-entry).

`GET /api/activity` takes `status` (`success`, `warning`, `error`), `page` and `per_page` (10, 25, 50, 100, 250), and returns `items`, `total`, `page`, `per_page`, `pages`. `POST /api/activity/clear` empties the log and returns `{"ok": true}`.

#### Activity entry

`id`, `ts` (also as `timestamp`), `status`, `kind` (such as `grab`, `rename`, `delete`, `batch`, `sync`, `ignore` or `other`), `action`, `title`, `year`, `detail`, `source`, `youtube_id`, `duration`. Fields that do not apply are `null`. The wording of `action` and `detail` can change.

### Settings

`GET /api/settings` returns:

- `settings`: `media_root`, `trailer_folder`, `filename_template`, `preferred_terms`, `excluded_terms`, `video_quality`, `container`, `max_concurrent_downloads`, `watch_interval_minutes`, `season_fallback`, `preferred_language` (blank, `original` or a two-letter code), `language_fallback` (`on`, `off`), `youtube_search`, `only_monitored`, `notify_success`, `notify_failure`, `activity_retention_days`, `auth_local_bypass`. All values are strings.
- `configured`: `tmdb`, `discord`.
- `auth`: `password`, `password_from_env`, `api_token`, `api_token_from_env`, `min_password_length`.
- `connections`: each [connection object](#connection-object).
- `app_version`.

`PUT /api/settings` changes only what you send, and returns the same as `GET`. It accepts any key of `settings`, plus:

- `tmdb_api_key`, `discord_webhook_url`; `clear_tmdb_api_key` or `clear_discord_webhook_url` set to `true` removes one.
- `connections`: the whole list, so a connection left out is removed. Each has `id`, `name`, `type` (`radarr`, `sonarr`), `url`, `api_key`, `path_from`, `path_to`. A blank `api_key` keeps the saved one only while the URL points to the same server (scheme, host and port); a different server needs the key again (`400`).
- `auth_password` (sets the password), `clear_auth_password` (turns login off) and `clear_auth_api_token`, the last two set to `true`.

| Request | Body and result |
|---|---|
| `POST /api/settings/api-token` | `{}`; returns `{"token": "..."}`, this once. 409 `password_required` without a password |
| `POST /api/settings/test/tmdb`, `.../discord` | optionally the key or URL to try; returns `ok`, `message`, `configured`. Saves nothing |
| `POST /api/settings/naming-preview` | `{"template"?, "folder"?, "container"?, "sample"?: {"title", "year"}}`; returns `{"path": "..."}` |
| `POST /api/connections/test` | one connection, as above (leave `id` out for a new one). **Saves it** if it answers; returns `ok`, `version`, `message`, `connection` |

A failed test is 400 `test_failed`.

#### Connection object

`id`, `name`, `type`, `url`, `path_from`, `path_to`, `configured` (has a URL and a key), `saved`, and `watch`: `initialized`, `last_check`, `last_error`, `last_trigger`, `pending`.

### yt-dlp

`GET /api/yt-dlp`, `POST /api/yt-dlp/check` (looks for a newer release) and `POST /api/yt-dlp/update` (installs it) each return `active`, `bundled`, `using_override`, `latest`, `up_to_date`, `last_checked`, `last_attempted`, `last_error` and `cookies` (`path`; `state` is `ok`, `none` or `unreadable`). A failed check or update is 502.
