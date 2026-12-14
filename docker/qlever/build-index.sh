#!/bin/bash
# Build a QLever index from all *.nt files of a directory.
#   build-index.sh <triples dir> <index dir>
# Writes <index dir>/cdc-skg-if.index.* and <index dir>/.triples.sha256 (hash of the triples it was built from).
set -euo pipefail

triples_dir=${1:?triples dir}
index_dir=${2:?index dir}
name=cdc-skg-if

shopt -s nullglob
files=("$triples_dir"/*.nt)
if [ ${#files[@]} -eq 0 ]; then
    echo "build-index: no .nt files in $triples_dir" >&2
    exit 1
fi

mkdir -p "$index_dir"
cd "$index_dir"
echo '{ "num-triples-per-batch": 1000000 }' > "$name.settings.json"
cat "${files[@]}" | /qlever/qlever-index -i "$name" -s "$name.settings.json" \
    --vocabulary-type on-disk-compressed -F ttl -f - > "$name.index-log.txt" 2>&1 \
    || { tail -20 "$name.index-log.txt" >&2; exit 1; }
cat "${files[@]}" | sha256sum | cut -d' ' -f1 > .triples.sha256
echo "build-index: $(tail -1 "$name.index-log.txt")"
