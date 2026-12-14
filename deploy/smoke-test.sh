#!/bin/bash
# Smoke test of a running stack (read-only requests only).
#
#   deploy/smoke-test.sh local [expected-triples]                     # the compose stack: 7019, 8000, 8176
#   deploy/smoke-test.sh https://graph-staging.skg-if.cessda.eu [expected-triples]
#   deploy/smoke-test.sh https://graph.skg-if.cessda.eu 2284272
#
# expected-triples is the "triples" value of the manifest.json of the triples release. Without it the count only has to
# be greater than zero. Exit status is non-zero if any check fails.
set -uo pipefail

target=${1:?usage: smoke-test.sh local|<base url> [expected-triples]}
expected=${2:-}

if [ "$target" = "local" ]; then
    sparql=http://localhost:${QLEVER_PORT:-7019}
    api=http://localhost:${API_PORT:-8000}
    ui=http://localhost:${UI_PORT:-8176}
    api_prefix=""
else
    base=${target%/}
    sparql=$base/sparql
    api=$base/api
    ui=$base
    api_prefix="/api"
fi

fail=0
ok()   { printf '  ok    %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; fail=1; }
query() { curl -s -m 30 -G "$sparql" --data-urlencode "query=$1" -H 'Accept: text/csv' | tail -n +2; }

echo "SPARQL endpoint: $sparql"
count=$(query 'SELECT (COUNT(*) AS ?n) WHERE {?s ?p ?o}' | head -1)
if [[ "$count" =~ ^[0-9]+$ ]] && [ "$count" -gt 0 ]; then
    if [ -n "$expected" ]; then
        [ "$count" = "$expected" ] && ok "triples: $count (matches the manifest)" || bad "triples: $count, manifest says $expected"
    else
        ok "triples: $count"
    fi
else
    bad "no answer to the count query"
fi

studies=$(query 'PREFIX cdc: <https://datacatalogue.cessda.eu/ns/cdc#>
PREFIX fabio: <http://purl.org/spar/fabio/>
SELECT (COUNT(DISTINCT ?w) AS ?n) WHERE { ?w a fabio:Work FILTER NOT EXISTS { ?w cdc:study_links ?x } }' | head -1)
[[ "$studies" =~ ^[0-9]+$ ]] && [ "$studies" -gt 0 ] && ok "studies: $studies" || bad "no studies in the graph"

pubs=$(query 'PREFIX cdc: <https://datacatalogue.cessda.eu/ns/cdc#>
SELECT (COUNT(DISTINCT ?p) AS ?n) WHERE { ?p cdc:study_links ?l ; cdc:kind ?k }' | head -1)
[[ "$pubs" =~ ^[0-9]+$ ]] && [ "$pubs" -gt 0 ] && ok "publications and software: $pubs" || bad "no publications in the graph"

prov=$(query 'PREFIX cdc: <https://datacatalogue.cessda.eu/ns/cdc#>
SELECT DISTINCT ?v WHERE { ?p cdc:provenance ?v } ORDER BY ?v' | tr -d '"' | tr '\n' ' ')
case "$prov" in *both*catalogue-only*external-only*) ok "provenance values: $prov";; *) bad "provenance values: '$prov'";; esac

echo "API: $api"
msg=$(curl -s -m 30 "$api/")
case "$msg" in *running*) ok "health: $msg";; *) bad "health answer: '$msg'";; esac
products=$(curl -s -m 30 "$api/products?page_size=1")
total=$(printf '%s' "$products" | grep -o '"total_items":[0-9]*' | head -1 | cut -d: -f2)
[ -n "$total" ] && [ "$total" -gt 0 ] && ok "/products total_items: $total" || bad "/products returned no total_items"
printf '%s' "$products" | grep -q "\"local_identifier\":\"[^\"]*${api_prefix}/products" \
    && ok "links carry the public path (${api_prefix:-none})" || bad "local_identifier does not contain ${api_prefix}/products"
id=$(query 'PREFIX cdc: <https://datacatalogue.cessda.eu/ns/cdc#>
PREFIX fabio: <http://purl.org/spar/fabio/>
SELECT ?w WHERE { ?w a fabio:Work FILTER NOT EXISTS { ?w cdc:study_links ?x } } LIMIT 1' | head -1 | tr -d '"' | sed 's#.*/##')
code=$(curl -s -m 30 -o /dev/null -w '%{http_code}' "$api/product?file_id=$id")
[ "$code" = "200" ] && ok "/product?file_id=$id" || bad "/product?file_id=$id returned $code"
code=$(curl -s -m 30 -o /dev/null -w '%{http_code}' "$api/docs")
[ "$code" = "200" ] && ok "/docs" || bad "/docs returned $code"

echo "UI: $ui"
loc=$(curl -s -m 30 -o /dev/null -w '%{http_code} %{redirect_url}' "$ui/")
case "$loc" in 302*/default) ok "/ redirects to /default";; *) bad "/ answered '$loc'";; esac
code=$(curl -s -m 30 -o /dev/null -w '%{http_code}' "$ui/default")
[ "$code" = "200" ] && ok "/default" || bad "/default returned $code"
if [ "$target" != "local" ]; then
    curl -s -m 30 "$ui/default" | grep -q "$target/sparql" && ok "UI points at $target/sparql" || bad "UI does not point at $target/sparql (SPARQL_PUBLIC_URL)"
fi

[ "$fail" = 0 ] && echo "ALL CHECKS PASSED" || echo "SOME CHECKS FAILED"
exit "$fail"
