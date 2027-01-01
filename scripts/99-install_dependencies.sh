#!/usr/bin/env bash
# =====================================================================
# Trailer Park — Dependency Installer
# Runs once at container startup to ensure all tools are available.
# =====================================================================

echo '[trailer-park] Installing dependencies...'

# Install ffmpeg, jq, curl and python3 (which yt-dlp needs) via apk if not already present
for _pkg in ffmpeg jq curl python3; do
    apk info -e "$_pkg" >/dev/null 2>&1 || apk add --no-cache "$_pkg"
done

# Always update yt-dlp — it breaks against YouTube changes frequently.
# It is installed only if it matches the checksum published with the release.
_base=https://github.com/yt-dlp/yt-dlp/releases/latest/download
_tmp=$(mktemp -d)
if curl -fsSL "$_base/yt-dlp" -o "$_tmp/yt-dlp" \
    && curl -fsSL "$_base/SHA2-256SUMS" -o "$_tmp/SHA2-256SUMS" \
    && (cd "$_tmp" && grep ' yt-dlp$' SHA2-256SUMS | sha256sum -c - >/dev/null 2>&1); then
    cp "$_tmp/yt-dlp" /usr/local/bin/yt-dlp && chmod 755 /usr/local/bin/yt-dlp
    echo "[trailer-park] yt-dlp $(yt-dlp --version 2>/dev/null) ready."
else
    echo '[trailer-park] WARNING: yt-dlp could not be downloaded and verified, so it was not installed.'
fi
rm -rf "$_tmp"
