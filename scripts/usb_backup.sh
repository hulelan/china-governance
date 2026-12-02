#!/bin/bash
# Copy the corpus to a USB disk, as a second copy beside DO Spaces. Run on the MAC.
#
#   ./scripts/usb_backup.sh "/Volumes/<USB>"                  # databases + droplet raw_html
#   ./scripts/usb_backup.sh "/Volumes/<USB>" --with-mac-raw   # also the old Desktop raw_html
#
# Layout under <USB>/cg-backup/ (re-running only redoes what changed):
#   db/documents-YYYYMMDD.db.gz[.part-aa ...]  newest nightly Spaces backup (~7.4 GB); last 2 kept
#   db/officials-YYYYMMDD.db.gz
#   raw_html/droplet/<site>.tar.gz[.part-..]   the droplet's saved pages, ONE ARCHIVE PER SITE
#   raw_html/mac-desktop/<site>.tar.gz         the ~144k pre-June pages that exist only on this Mac
#   raw_html/*/<site>.sig                      "files newest_mtime": an unchanged site is skipped
#   MANIFEST.txt                               sizes, sha256, per-site file counts
#
# Works on FAT32 as well as exFAT/APFS. FAT32 cannot hold a file of 4 GB or more, so every
# stream is cut into 3900 MB parts by `split`; restore with `cat X.part-* > X`. Per-site
# archives rather than loose files because FAT32 caps a directory at ~65k entries (a long
# name takes 2-3) and writes tens of thousands of small files very slowly.
#
# Databases come from Spaces, not the live file: the nightly backup is a consistent
# VACUUM INTO snapshot, a copy of the live WAL database is not. The Spaces secret stays on
# the droplet; scripts/spaces_presign.py hands out 6-hour URLs.
set -euo pipefail

DROPLET=root@104.236.88.45
REPO=/root/china-governance
MAC_RAW="$HOME/Desktop/claude_code/china-governance/raw_html"
PART=3900m

DEST="${1:-}"
WITH_MAC_RAW=0
[ "${2:-}" = "--with-mac-raw" ] && WITH_MAC_RAW=1
if [ -z "$DEST" ] || [ ! -d "$DEST" ]; then
  echo "usage: $0 /Volumes/<USB> [--with-mac-raw]   (the disk must be mounted)" >&2
  exit 2
fi
FS=$(diskutil info "$DEST" 2>/dev/null | awk -F: '/File System Personality/ {gsub(/^ +/,"",$2); print $2}')
echo "Disk: $DEST  filesystem: ${FS:-unknown}"

ROOT="$DEST/cg-backup"
mkdir -p "$ROOT/db" "$ROOT/raw_html/droplet"

# write stdin to $1, or to $1.part-aa, -ab ... when it would reach 4 GB
store_stream() {
  local out="$1"
  rm -f "$out" "$out".part-* "$out".tmp.part-*
  split -b "$PART" - "$out.tmp.part-"
  local parts=("$out".tmp.part-*)
  if [ "${#parts[@]}" -eq 1 ]; then
    mv "${parts[0]}" "$out"
  else
    for p in "${parts[@]}"; do mv "$p" "${p/.tmp.part-/.part-}"; done
  fi
}
# print the stored file(s) for $1 to stdout
read_stored() { if [ -f "$1" ]; then cat "$1"; else cat "$1".part-*; fi; }
stored_size() {
  if [ -f "$1" ]; then stat -f %z "$1"
  else cat "$1".part-* 2>/dev/null | wc -c | tr -d ' '; fi
}

# ---- 1. databases, from the newest nightly backup in Spaces ----
echo "== Databases"
LIST=$(ssh -o ConnectTimeout=15 "$DROPLET" \
  "cd $REPO && set -a && . ./.env && set +a && .venv/bin/python3 scripts/spaces_presign.py" < /dev/null)
while IFS=$'\t' read -r NAME SIZE URL; do
  [ -z "$NAME" ] && continue
  OUT="$ROOT/db/$NAME"
  if [ "$(stored_size "$OUT")" = "$SIZE" ]; then
    echo "   $NAME already on disk"
  else
    echo "   downloading $NAME ($((SIZE / 1000000)) MB)"
    # --http1.1: a multi-GB HTTP/2 stream from Spaces was reset mid-body (curl 92), which
    # --retry does not cover
    curl -fsSL --http1.1 --retry 5 "$URL" | store_stream "$OUT"
    GOT=$(stored_size "$OUT")
    [ "$GOT" = "$SIZE" ] || { echo "   SIZE MISMATCH for $NAME: $GOT vs $SIZE" >&2; exit 1; }
  fi
  echo "   checking $NAME is an intact gzip"
  read_stored "$OUT" | gzip -t
  STEM="${NAME%%-*}"
  ls -1 "$ROOT/db/" | grep -E "^$STEM-[0-9]{8}\.db\.gz" | sed -E 's/\.part-..$//' | sort -u -r \
    | tail -n +3 | while read -r OLD; do
      echo "   removing older $OLD"; rm -f "$ROOT/db/$OLD" "$ROOT/db/$OLD".part-*
    done
done <<< "$LIST"

# ---- 2. the droplet's raw_html, one archive per site ----
echo "== raw_html from the droplet"
SIGS=$(ssh "$DROPLET" "cd $REPO/raw_html && for d in */; do d=\${d%/}; \
  find \"\$d\" -type f -printf '%T@\n' | awk -v s=\"\$d\" '{n++; if(\$1>m)m=\$1} END{printf \"%s\t%d %d\n\", s, n, m}'; done" < /dev/null)
N=0; SKIP=0
while IFS=$'\t' read -r SITE SIG; do
  [ -z "$SITE" ] && continue
  OUT="$ROOT/raw_html/droplet/$SITE.tar.gz"
  if [ -f "$OUT.sig" ] && [ "$(cat "$OUT.sig")" = "$SIG" ]; then SKIP=$((SKIP+1)); continue; fi
  echo "   $SITE ($SIG)"
  ssh "$DROPLET" "tar -C $REPO/raw_html -czf - '$SITE'" < /dev/null | store_stream "$OUT"
  read_stored "$OUT" | gzip -t
  echo "$SIG" > "$OUT.sig"; N=$((N+1))
done <<< "$SIGS"
echo "   archived $N sites, $SKIP unchanged"

# ---- 3. the Mac-only pages (iCloud downloads each file as tar reads it: slow once) ----
if [ "$WITH_MAC_RAW" = 1 ]; then
  echo "== raw_html from the old Desktop checkout"
  mkdir -p "$ROOT/raw_html/mac-desktop"
  for D in "$MAC_RAW"/*/; do
    SITE=$(basename "$D"); OUT="$ROOT/raw_html/mac-desktop/$SITE.tar.gz"
    SIG="$(find "$D" -type f | wc -l | tr -d ' ') $(find "$D" -type f -exec stat -f %m {} + | sort -n | tail -1)"
    if [ -f "$OUT.sig" ] && [ "$(cat "$OUT.sig")" = "$SIG" ]; then continue; fi
    echo "   $SITE ($SIG)"
    # bsdtar -z pads the gzip stream to a 10 KB block, which `gzip -t` calls trailing
    # garbage, so compress with a separate gzip instead
    tar -C "$MAC_RAW" -cf - "$SITE" | gzip -6 | store_stream "$OUT"
    read_stored "$OUT" | gzip -t
    echo "$SIG" > "$OUT.sig"
  done
fi

# ---- 4. manifest ----
echo "== Manifest"
{
  echo "China governance corpus, USB copy"
  echo "written: $(date -u '+%Y-%m-%d %H:%M UTC')   disk filesystem: ${FS:-unknown}"
  echo
  for F in $(ls -1 "$ROOT/db/" | sed -E 's/\.part-..$//' | sort -u); do
    echo "db/$F  $(stored_size "$ROOT/db/$F") bytes  sha256 $(read_stored "$ROOT/db/$F" | shasum -a 256 | cut -d' ' -f1)"
  done
  for KIND in droplet mac-desktop; do
    [ -d "$ROOT/raw_html/$KIND" ] || continue
    T=$( (cat "$ROOT/raw_html/$KIND"/*.sig 2>/dev/null || true) | awk '{s+=$1} END{print s+0}')
    echo "raw_html/$KIND: $( (ls "$ROOT/raw_html/$KIND"/*.sig 2>/dev/null || true) | wc -l | tr -d ' ') sites, $T files"
  done
  echo
  echo "Restore a database:  cat documents-YYYYMMDD.db.gz.part-* | gunzip > documents.db"
  echo "Restore saved pages: cat <site>.tar.gz[.part-*] | tar -xzf -"
} > "$ROOT/MANIFEST.txt"
cat "$ROOT/MANIFEST.txt"
echo "Done. Eject the disk before unplugging it."
