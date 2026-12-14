<!--
Text block for the docker-caddy host document. Paste the parts where they belong:
  - the row in the §7 applications table
  - section 9d after 9c (Uptime Kuma)
  - the Caddy network list sentence in §4
  - the cheatsheets as 14.8 and 14.9, and the triage rows in 14.7
-->

## §7 table row

| App | Public URL(s) | Kind | Environments | Deploy trigger |
|---|---|---|---|---|
| CDC SKG-IF Graph | graph.skg-if.cessda.eu, graph-staging.skg-if.cessda.eu | QLever + QLever UI + FastAPI, 3 containers per stack | staging + prod | staging auto (Watchtower); prod manual (`deploy.sh`) |

## §4 addition

Caddy is also attached to `cdc-graph-net` and `cdc-graph-staging-net`.

## 9d. CDC SKG-IF Graph

Repository: github.com/cessda/cessda.cdc.skg-if.graph
Registry: ghcr.io/cessda/cdc-skg-if-graph-qlever, ghcr.io/cessda/cdc-skg-if-graph-ui, ghcr.io/cessda/cdc-skg-if-graph-api (all private)
Default branch: main
Public URLs: graph.skg-if.cessda.eu (production), graph-staging.skg-if.cessda.eu (staging)

The CESSDA Data Catalogue as an SKG-IF RDF graph, with the publications found for each study (catalogue, OpenAIRE
ScholeXplorer, OpenCitations). One stack per environment, three containers each:

| Service | What it is | Port | Public path |
|---|---|---|---|
| `qlever` | QLever SPARQL server. The index is built into the image, so the image is the graph. | 7019 | `/sparql` |
| `ui` | QLever UI with our backend, prefixes and 26 example queries | 7000 | `/` (redirects to `/default`) |
| `api` | FastAPI serving SKG-IF `/products` and `/product` on top of QLever | 8000 | `/api` |

### Design notes
- **The graph is part of the image.** CI builds the index from a compressed triples archive, so staging and production
  run exactly the graph that was tested, and a rollback is a previous image tag. Nothing is built on this host.
- **One hostname per environment, routed by path.** Caddy strips the `/sparql` and `/api` prefixes. The API is told its
  prefix through `ROOT_PATH=/api`, so the URLs it returns are correct.
- **Stack-internal network.** `api` reaches `qlever` as `qlever:7019` on the stack's `internal` network. Caddy only
  sees the three aliases on the Caddy-facing network.
- **The SPARQL endpoint is public and read-only.** The browser calls it directly (the UI's backend address is
  `https://<host>/sparql`). `ACCESS_TOKEN` protects only QLever's admin commands. Queries are capped by a 30 s timeout and
  `QLEVER_MEMORY_MAX`, and the container has `mem_limit` and `cpus`.
- **No published ports, no Docker socket.** Caddy is the only ingress.
- **Pinned production.** Production has no Watchtower label and is pinned in `.env` by `deploy.sh`, so a plain
  `docker compose up -d` cannot move to another tag.
- **Updating the data means a new image.** The triples are made on a workstation, uploaded as a GitHub release asset
  (`data-<date>`), and `data/TRIPLES_RELEASE` in the repo names it. A merge to `main` builds and checks the image
  (the loaded triple count must equal the archive's `manifest.json`), then pushes it.

### Image tags
| Tag | Created by | Consumed by | Mutable |
|---|---|---|---|
| `:staging` | every merge to `main` | staging stack (Watchtower) | yes |
| `:sha-<commit>` | every merge to `main` | rollback / promotion | no |
| `:v<VERSION>` | GitHub Release (`release.yml` re-tags the image of that commit, no rebuild) | production (`deploy.sh`) | no |
| `:latest` | GitHub Release | fallback default in the compose file | yes |

Base images (`adfreiburg/qlever`, `adfreiburg/qlever-ui`) are pinned by digest in the Dockerfiles. An index only loads
with the QLever version that built it, so they are bumped deliberately.

### Host configuration
Directories (compose files are in the repo under `deploy/`):
```
/srv/apps/cdc-graph/            docker-compose.yml  deploy.sh  .env
/srv/apps/cdc-graph-staging/    docker-compose.yml  .env
```
`.env` (not committed):
```
ACCESS_TOKEN=<long random secret>      # QLever prints it in its own log: restrict who can read container logs
CDC_GRAPH_TAG=v0.1.0                   # production only, written by deploy.sh
# optional: QLEVER_MEMORY_MAX=2G  QLEVER_MEM_LIMIT=3g  QLEVER_THREADS=2
```
Aliases on the Caddy-facing networks:

| Stack | Network | Aliases |
|---|---|---|
| production | `cdc-graph-net` | `cdc-graph-qlever-prod`, `cdc-graph-ui-prod`, `cdc-graph-api-prod` |
| staging | `cdc-graph-staging-net` | `cdc-graph-qlever-staging`, `cdc-graph-ui-staging`, `cdc-graph-api-staging` |

Caddyfile (`deploy/Caddyfile.snippet`):
```caddyfile
graph.skg-if.cessda.eu {
    handle_path /sparql* {
        reverse_proxy cdc-graph-qlever-prod:7019
    }
    handle_path /api/* {
        reverse_proxy cdc-graph-api-prod:8000
    }
    handle {
        reverse_proxy cdc-graph-ui-prod:7000
    }
}

graph-staging.skg-if.cessda.eu {
    handle_path /sparql* {
        reverse_proxy cdc-graph-qlever-staging:7019
    }
    handle_path /api/* {
        reverse_proxy cdc-graph-api-staging:8000
    }
    handle {
        reverse_proxy cdc-graph-ui-staging:7000
    }
}
```
Attach Caddy to both networks in two places in `/srv/caddy/docker-compose.yml` (`services.caddy.networks` and the
top-level `networks:` as `cdc-graph-net: {external: true}` and `cdc-graph-staging-net: {external: true}`).

### First-time rollout (in order)
Do staging first, then repeat for production.
```bash
# DNS first, must resolve to the floating IP or the ACME challenge fails
dig +short graph-staging.skg-if.cessda.eu

# GHCR: the host's token needs read access to the three new private packages (a 403 on pull is the tell)
docker pull ghcr.io/cessda/cdc-skg-if-graph-qlever:staging
docker pull ghcr.io/cessda/cdc-skg-if-graph-ui:staging
docker pull ghcr.io/cessda/cdc-skg-if-graph-api:staging

# Network, stack directory, files
docker network create cdc-graph-staging-net
sudo mkdir -p /srv/apps/cdc-graph-staging && sudo chown -R debian:debian /srv/apps/cdc-graph-staging
#   copy deploy/cdc-graph-staging/docker-compose.yml there, create .env with ACCESS_TOKEN
cd /srv/apps/cdc-graph-staging && docker compose up -d

# Attach Caddy (network in two places + Caddyfile block), then reload
cd /srv/caddy && docker compose up -d
docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile

# Verify
docker exec caddy getent hosts cdc-graph-qlever-staging cdc-graph-ui-staging cdc-graph-api-staging   # must resolve, else 502
curl -s -G https://graph-staging.skg-if.cessda.eu/sparql \
  --data-urlencode 'query=SELECT (COUNT(*) AS ?n) WHERE {?s ?p ?o}' -H 'Accept: text/csv'    # equals the manifest count
curl -s 'https://graph-staging.skg-if.cessda.eu/api/products?page_size=1'                      # total_items, URLs start with /api
curl -sI https://graph-staging.skg-if.cessda.eu/                                              # 302 to /default
```
Production: same steps with `cdc-graph-net`, `/srv/apps/cdc-graph`, `deploy.sh v<VERSION>` instead of `docker compose up -d`.

### Functional smoke test
Healthchecks only show that the processes answer. After every deploy run `deploy/smoke-test.sh https://<host> <expected-triples>`
from the repository (read-only requests; `<expected-triples>` is the `triples` value of the release's `manifest.json`), and open the UI.
The manual version of the same checks:
1. `/sparql` with the count query above, compare with `manifest.json` of the release.
2. `/api/products?filter=identifiers.scheme:doi&page_size=1` returns a study.
3. Open `https://<host>/`, pick an example query (for example "14. Publication types by provenance") and run it.
   An error mentioning an address with a different host means the UI's `SPARQL_PUBLIC_URL` is wrong.

### Known limitations
- The first build needs a release named in `data/TRIPLES_RELEASE`; a missing release fails `build.yml`.
- The UI page loads jQuery and Bootstrap from public CDNs (the browser needs internet access).
- Registered w3id IRIs for publications (`cessda_product_literature_<id>`) redirect to `skg-if.cessda.eu/products/...`,
  which does not serve them yet.
- Staging and production share this host's RAM and CPU with the other apps. Check the sizing before raising
  `QLEVER_MEMORY_MAX`.

## 14.8 CDC SKG-IF Graph: ship a change to STAGING (automatic)

New data or code, no server access needed.
```bash
# Workstation: new triples (only for a data update)
bin/package_triples.sh <date> OUT/<run>/ALL_publications.jsonld
gh release create data-<date> OUT/triples-<date>/triples-<date>.tar.gz OUT/triples-<date>/manifest.json \
   --repo cessda/cessda.cdc.skg-if.graph --title "Triples <date>"
echo data-<date> > data/TRIPLES_RELEASE      # in cessda.cdc.skg-if.graph, then PR -> review -> merge to main
```
Merge triggers `build.yml`: builds the images, checks the triple count against the manifest, pushes `:staging`. Watchtower
recreates the staging containers within about 2 minutes.
```bash
docker logs -f watchtower-watchtower-1
docker compose -f /srv/apps/cdc-graph-staging/docker-compose.yml ps
```
Then run the smoke test above against `graph-staging.skg-if.cessda.eu`.

## 14.9 CDC SKG-IF Graph: promote to PRODUCTION (manual)

Two actions: publish a release (creates the production tags), then deploy.
```bash
# 1. GitHub: bump VERSION via PR if the number changes, then Releases -> Draft new release
#    tag v<VERSION> (must match VERSION) -> Publish. Watch Actions -> "Promote images on release".

# 2. On the host
cd /srv/apps/cdc-graph
./deploy.sh v<VERSION>                  # writes the pin to .env, pulls, restarts
docker compose ps
curl -sI https://graph.skg-if.cessda.eu/
```
Then run the smoke test against `graph.skg-if.cessda.eu`. Rollback: `./deploy.sh v<PREVIOUS_VERSION>` (the previous graph
comes back with the previous image).

## §14.7 triage rows

| Symptom | First thing to check |
|---|---|
| CDC graph: 502 on `/sparql`, `/api` or `/` | Caddy attached to `cdc-graph-net` / `cdc-graph-staging-net`? Aliases resolve? `docker exec caddy getent hosts cdc-graph-qlever-prod` |
| CDC graph: UI loads but queries fail ("Cannot reach ...") | `SPARQL_PUBLIC_URL` in the UI service must be the public `https://<host>/sparql`, the browser calls it directly |
| CDC graph: `qlever` container restarts | `docker compose logs qlever`: `ACCESS_TOKEN` missing in `.env`, or `mem_limit` below `QLEVER_MEMORY_MAX` |
| CDC graph: API links point to the wrong path | `ROOT_PATH` must be `/api` in the compose file |
| CDC graph: triple count differs from the manifest | Wrong image tag deployed, or the release asset changed: check `data/TRIPLES_RELEASE` and `docker compose images` |
| CDC graph: pull fails (403) | The GHCR token needs read access to each of the three packages |
