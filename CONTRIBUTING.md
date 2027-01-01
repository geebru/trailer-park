# Contributing to Trailer Park

Thank you for helping improve Trailer Park.

## Before you start

- Check existing issues and pull requests before starting substantial work.
- For significant features or behavior changes, open an issue first to discuss the intended behavior and compatibility.
- Keep pull requests focused. Separate unrelated fixes, refactoring and features.
- Never include API keys, tokens, webhook URLs, personal media paths or downloaded media in issues, logs or commits.

## Development

Clone the repository and start the dev stack, which runs the app from your checkout against mock Radarr and Sonarr and a fake library. No real media or Arr instances are needed:

```bash
python dev/stack.py up
```

[dev/README.md](dev/README.md) has the details. The layout of the code, the front end rules, the API conventions and the behavior that must not change are in [AGENTS.md](AGENTS.md), which applies to people as much as to coding agents.

## Rules for the download and file code

- Keep every trailer write, rename and deletion inside the media folder, and only on files recognized as trailers.
- Never create a media folder. Trailers are written only into a folder the Arr has already created; a missing one is a `folder_missing` result.
- Every path that gives up on a grab leaves a trace: an Activity entry or at least a container log line.
- Paths with spaces, Unicode and brackets, such as `[tmdbid-123456]`, must work.
- Cancelling a batch stops queued downloads from starting; running ones finish. The concurrency limit (1–4) holds across the interface, batches, the watcher and the command line.
- The watcher's first check only records a baseline. It never backfills.
- TMDB's `/videos` returns English only unless `include_video_language` is set. Keep requesting English, the title's original language and `null`.
- Show-level trailers come before season trailers, and a later season's trailer never outranks a spoiler-free one.
- Use a series' own `tmdbId` first, then TMDB `/find` by TVDB ID, then IMDb ID.
- The YouTube search fallback stays opt-in, with its filters: loosening them trades misses for wrong-show grabs.
- Only errors about the video itself move on to the next candidate. Bot checks, network errors and timeouts stop the loop.
- Keep the difference between the bundled yt-dlp and the updated copy in `/config`, and keep the checksum check on updates. Update checks never install by themselves.
- Treat webhook URLs and API keys as secrets. A failed notification must not affect media operations.
- Existing settings, including the v0.5.x migration, and the state in `/config` survive upgrades.

## Testing

Unit tests are in `tests/` and run on every pull request. The app needs Linux, so on Windows or macOS run them in a container:

```bash
docker run --rm -v "$PWD:/src" -w /src python:3.15-alpine sh -c "pip install -q -r requirements.txt && python -m unittest discover -s tests"
```

Add a test when you change how files are handled. For interface changes, check the page at 1280 px and 390 px and run [axe](dev/axe/README.md). In the pull request, say what you ran and what you could not.

Never try destructive operations on your only copy of a media library.

## Pull requests

Branch from `main` and use [Conventional Commits](https://www.conventionalcommits.org/). Pull request and issue titles take the same form, `type(scope): subject`, such as `fix(sidebar): stop the tooltip being clipped`, and a check enforces it because the title becomes the squash commit. The pull request template says what to describe. Mark a change users must act on with `!` and a `BREAKING CHANGE:` note.

By contributing, you agree that your contribution is licensed under the project's [MIT License](LICENSE).

## Releases

Versions, `CHANGELOG.md` and releases are made by release-please from the commit history; don't edit them by hand. The maintainer:

1. Reviews the open release pull request.
2. Closes and reopens it, because a workflow opens it and so its required checks don't start by themselves. Then merges it. That tags `vX.Y.Z` and creates the GitHub release.
3. Checks the release run in the Actions tab. It scans the history for secrets, then builds, smoke tests, vulnerability scans and publishes the `linux/amd64` and `linux/arm64` images to `ghcr.io/geebru/trailer-park` as `X.Y.Z`, `X.Y` and `latest` (and `X` from 1.0). The vulnerability scan stops the publish on a high or critical finding that has a fix: fix it, or list one that does not apply in `.grype.yaml` with the reason.
4. Adds any upgrade steps to the GitHub release that the generated notes miss.

To roll back, point your compose file at the previous version tag and recreate the container. An older version does not undo changes already made to settings or media, so keep a backup of `/config`.

## Reporting bugs and security issues

Open ordinary bugs as issues, with the version, how you run it, the steps, what you expected, what happened and sanitized logs. Report vulnerabilities privately, as [SECURITY.md](SECURITY.md) describes.
