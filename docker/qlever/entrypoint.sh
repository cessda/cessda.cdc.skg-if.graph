#!/bin/bash
# Start the QLever server. If a triples folder is mounted at $TRIPLES_DIR and differs from what the baked index was
# built from, rebuild the index first (restart to refresh); a failed rebuild keeps the old index.
set -euo pipefail

name=cdc-skg-if
: "${INDEX_DIR:=/index}" "${TRIPLES_DIR:=/data/triples}"

if [ -z "${ACCESS_TOKEN:-}" ]; then
    echo "entrypoint: ACCESS_TOKEN must be set (it protects the admin commands of the server)" >&2
    exit 1
fi

shopt -s nullglob
triples=("$TRIPLES_DIR"/*.nt)
if [ ${#triples[@]} -gt 0 ]; then
    new=$(cat "${triples[@]}" | sha256sum | cut -d' ' -f1)
    old=$(cat "$INDEX_DIR/.triples.sha256" 2>/dev/null || true)
    if [ "$new" != "$old" ]; then
        echo "entrypoint: triples in $TRIPLES_DIR changed, rebuilding the index"
        work="$INDEX_DIR/.build"
        rm -rf "$work"
        if build-index.sh "$TRIPLES_DIR" "$work"; then
            rm -f "$INDEX_DIR/$name".index.* "$INDEX_DIR/$name".vocabulary.* "$INDEX_DIR/$name".internal.* \
                  "$INDEX_DIR/$name".meta-data.json "$INDEX_DIR/$name".settings.json
            mv "$work"/* "$work"/.triples.sha256 "$INDEX_DIR"/
            rm -rf "$work"
        else
            echo "entrypoint: rebuild FAILED, keeping the existing index" >&2
            rm -rf "$work"
        fi
    else
        echo "entrypoint: triples unchanged, using the existing index"
    fi
fi

cd "$INDEX_DIR"
exec /qlever/qlever-server -i "$name" -j "$QLEVER_THREADS" -p 7019 -m "$QLEVER_MEMORY_MAX" \
    -c "$QLEVER_CACHE" -e "$QLEVER_CACHE_ENTRY" -k 200 -s "$QLEVER_TIMEOUT" -a "$ACCESS_TOKEN" \
    --index-description "CESSDA Data Catalogue as SKG-IF RDF"
