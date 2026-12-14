# CDC SKG-IF Graph

The CESSDA Data Catalogue as an [SKG-IF](https://skg-if.github.io/) RDF graph, with the publications and software found for
each study. It is queryable with SPARQL (QLever) and through a small SKG-IF style REST API.

| | Staging | Production |
|---|---|---|
| UI (SPARQL editor, 33 example queries) | https://graph-staging.skg-if.cessda.eu/ | https://graph.skg-if.cessda.eu/ |
| SPARQL endpoint | https://graph-staging.skg-if.cessda.eu/sparql | https://graph.skg-if.cessda.eu/sparql |
| API | https://graph-staging.skg-if.cessda.eu/api/products | https://graph.skg-if.cessda.eu/api/products |

Contents: [How it fits together](#how-it-fits-together) · [Quick start](#quick-start-local) · [Endpoints](#endpoints) ·
[Development](#development) · [Testing](#testing) · [Data and triples](#data-and-triples) ·
[Git workflow: staging and production](#git-workflow-staging-and-production) · [Deployment on the host](#deployment-on-the-host) ·
[Things to know](#things-to-know) · [Review checklist](#review-checklist) · [Appendix](#appendix-manual-steps-without-docker-compose)

---

## How it fits together

```
 workstation                         GitHub                                   docker host (docker-caddy)
 ───────────                         ──────                                   ──────────────────────────
 harvested DDI XML ─┐
 publications JSON-LD ─┤ bin/package_triples.sh      release "data-<date>"        Caddy (HTTPS, one hostname per environment)
                    └──► triples-<date>.tar.gz ──►  triples-<date>.tar.gz   ┌──► /        QLever UI       (ui)
                         manifest.json              manifest.json           ├──► /sparql  QLever server   (qlever)
                                                         │                  └──► /api     FastAPI         (api)
 pull request ──► merge to main ──► CI (build.yml) ◄─────┘   builds 3 images, checks the triple count,
                                    │                        pushes :staging  ──► Watchtower ──► staging stack
 GitHub release v<VERSION> ──► CI (release.yml) re-tags the same images ──► ./deploy.sh v<VERSION> ──► production stack
```

- The **graph is baked into the QLever image** (the index is built at image build time from the triples archive).
  Staging and production therefore run exactly the graph that was tested, and a rollback is a previous image tag.
- Three images, all built from this repository: `ghcr.io/cessda/cdc-skg-if-graph-{qlever,ui,api}`.
- The triples are made **outside this repository** (on a workstation, see [Data and triples](#data-and-triples)) and handed
  over as a GitHub release asset.

Repository layout:
```
docker/qlever/        QLever image: build-index.sh (index at image build), entrypoint.sh (start, optional rebuild)
docker/ui/            QLever UI image: Qleverfile-ui.yml = backend, prefixes and the 33 example queries
docker/api/           API image
docker-compose.yml    the whole stack for local use
deploy/               what the docker host needs: compose files (prod, staging), deploy.sh, Caddyfile.snippet,
                      smoke-test.sh, host-doc.md (text for the host document)
.github/workflows/    build.yml (merge to main: build + push :staging), release.yml (release: re-tag, no rebuild)
data/TRIPLES_RELEASE  name of the GitHub release whose triples the next build uses
VERSION               version of the next production release (release tag must be v<VERSION>)
src/                  converter (DDI to SKG-IF RDF) and the API
shapes/, notebooks/   SHACL shapes and a notebook that validates the converter output
```

---

## Quick start (local)

Needs Docker with the compose plugin, about 4 GB RAM and 2 GB disk. No Python needed for this.

```bash
git clone git@github.com:cessda/cessda.cdc.skg-if.graph.git && cd cessda.cdc.skg-if.graph
mkdir -p data

# 1. the triples of the current release (see "Data and triples")
tag=$(cat data/TRIPLES_RELEASE)                       # for example data-20261211
base=https://github.com/cessda/cessda.cdc.skg-if.graph/releases/download/$tag
curl -L -o data/triples.tar.gz   "$base/triples-${tag#data-}.tar.gz"
curl -L -o data/manifest.json    "$base/manifest.json"

# 2. build the three images and start them (about 2 minutes the first time)
docker compose up -d --build
docker compose ps                                     # wait until all three are "healthy"

# 3. check it
deploy/smoke-test.sh local "$(python3 -c "import json;print(json.load(open('data/manifest.json'))['triples'])")"
```

Then open:
- UI: http://localhost:8176/ (redirects to `/default`; the "Example queries" menu has 33 queries)
- SPARQL: http://localhost:7019
- API: http://localhost:8000/products and http://localhost:8000/docs

**Working on a VM and opening it from another machine?** The UI sends the SPARQL queries from your *browser*, so give it the
address your browser can reach, otherwise queries fail with "Cannot reach":
```bash
SPARQL_PUBLIC_URL=http://<vm-address>:7019 docker compose up -d --build ui
```

Stop with `docker compose stop`, remove with `docker compose down`. Ports can be changed with `QLEVER_PORT`, `UI_PORT` and
`API_PORT` (useful if something else uses 7019, 8176 or 8000).

---

## Endpoints

Paths are the same everywhere; only the base differs. Local: UI `:8176`, SPARQL `:7019`, API `:8000`. Deployed: one hostname,
the SPARQL endpoint under `/sparql` and the API under `/api`.

| What | Local | Deployed (`https://graph[-staging].skg-if.cessda.eu`) | Notes |
|---|---|---|---|
| UI | `http://localhost:8176/` | `/` | redirects to `/default` |
| SPARQL (GET or POST) | `http://localhost:7019` | `/sparql` | `Accept: text/csv`, `application/sparql-results+json`, ... |
| SPARQL server stats | `http://localhost:7019/?cmd=stats` | `/sparql?cmd=stats` | also the container healthcheck |
| API health | `http://localhost:8000/` | `/api/` | `{"message":"QLever CDC SKG-IF API is running"}` |
| Studies (paged) | `/products?page=1&page_size=10` | `/api/products?...` | SKG-IF search result page, `filter=` below |
| One study | `/product?file_id=<64-hex id>` | `/api/product?file_id=...` | the id is the harvested file name |
| API docs | `/docs`, `/redoc`, `/openapi.json` | `/api/docs`, ... | generated by FastAPI |

Admin commands of the QLever server (clear cache, change settings) need the `ACCESS_TOKEN` of that environment.

### API filters (`/products?filter=<key>:<value>`)
| Filter | Example |
|---|---|
| `identifiers.id` (study DOI or other id) | `identifiers.id:10.60686%2Ft-fsd3217` |
| `identifiers.scheme` | `identifiers.scheme:doi` |
| `contributions.by.name` (author name, partial) | `contributions.by.name:statistics%20finland` |
| `contributions.by.identifiers.scheme` | `orcid` or `ror` |
| `search.title_abstract` | `search.title_abstract:health` |
| `topics.cessda.id` | `topics.cessda.id:economics` |
```bash
curl 'http://localhost:8000/products?filter=identifiers.scheme:doi&page=1&page_size=10'
curl 'http://localhost:8000/product?file_id=7e3c6fee8b0086785724ab698588433727629380e2ee04b7da1d34d94a0a82e4'
```
The API only serves **studies** (SKG-IF research products). Publications and software are in the graph, so query them with SPARQL
(see the example queries in the UI).

### SPARQL from the command line
```bash
curl -s -G http://localhost:7019 --data-urlencode 'query=SELECT (COUNT(*) AS ?n) WHERE {?s ?p ?o}' -H 'Accept: text/csv'
```

### Identifiers
Studies are named `https://w3id.org/skg-if/ontology/<id>` in the graph. Each study, publication and software record is also linked with
`owl:sameAs` to its registered IRI: `https://w3id.org/cessda/cessda_product_research_data_<id>` (redirects to the catalogue page
of the study), `cessda_product_literature_<id>` and `cessda_product_research_software_<id>` (these redirect to
`skg-if.cessda.eu`, which does not serve them yet).

---

## Development

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12 for working on the code (the images do not need them on the host):
```bash
uv sync
```

### Edit-and-run loop for the API
Run QLever and the UI in Docker, and the API on the host with auto-reload (it finds QLever at `localhost:7019` by default):
```bash
docker compose up -d --build qlever ui
uv run uvicorn cessda_cdc_skg_if_graph.qlever_api.api:app --reload --log-level debug     # http://localhost:8000
```
The SPARQL queries behind the API are in `src/cessda_cdc_skg_if_graph/qlever_api/qlever_queries.py` and `sparql_query/`.

### Change one container and rebuild it
```bash
docker compose up -d --build api        # or: qlever, ui   (add SPARQL_PUBLIC_URL=... for ui, see Quick start)
docker compose logs -f api
```
- **Example queries and prefixes of the UI:** edit `docker/ui/Qleverfile-ui.yml` (`examples:` list, each with `name`, `sort_key`,
  `query`; every query should carry its own `PREFIX` lines), then rebuild `ui`. The 33 examples are also a good set of queries to
  try on the data.
- **QLever settings:** `docker/qlever/entrypoint.sh` and the environment variables below.

### Try new triples without rebuilding the image ("restart to refresh")
Put the `.nt` files in `data/triples/` and restart QLever:
```bash
mkdir -p data/triples && tar -xzf /path/to/triples-<date>.tar.gz -C data/triples
docker compose restart qlever
docker compose logs qlever | grep entrypoint        # "rebuilding the index" or "triples unchanged"
```
If the files differ from what the image was built from, the index is rebuilt at start. A failed rebuild (for example a broken file)
keeps the old index and says so in the log.

### Environment variables
| Variable | Used by | Default | Meaning |
|---|---|---|---|
| `ACCESS_TOKEN` | qlever | local: `dev-token-change-me`; hosts: from `.env` | protects QLever's admin commands; the container refuses to start without it |
| `QLEVER_MEMORY_MAX`, `QLEVER_CACHE`, `QLEVER_CACHE_ENTRY`, `QLEVER_TIMEOUT`, `QLEVER_THREADS` | qlever | `2G`, `1G`, `512M`, `30s`, 4 (hosts: 2) | memory for queries, cache sizes, query timeout |
| `QLEVER_MEM_LIMIT` | host compose files | `3g` | hard memory limit of the container |
| `SPARQL_PUBLIC_URL` | ui | `http://localhost:7019` | the SPARQL address **as seen by the browser** |
| `QLEVER_URL` | api | `http://localhost:7019` (compose: `http://qlever:7019`) | where the API finds QLever |
| `ROOT_PATH` | api | empty (hosts: `/api`) | path prefix removed by the reverse proxy, keeps the links in API answers right |
| `QLEVER_PORT`, `UI_PORT`, `API_PORT` | local compose | 7019, 8176, 8000 | published ports |
| `CDC_GRAPH_TAG` | host compose files | staging: `staging`; production: set by `deploy.sh` | image tag to run |

---

## Testing

There are **no unit tests** in this repository yet. What exists:

1. **Smoke test of a running stack** (read-only requests): `deploy/smoke-test.sh`
   ```bash
   deploy/smoke-test.sh local <expected-triples>                                    # the local compose stack
   deploy/smoke-test.sh https://graph-staging.skg-if.cessda.eu <expected-triples>
   deploy/smoke-test.sh https://graph.skg-if.cessda.eu <expected-triples>
   ```
   `<expected-triples>` is the `triples` value in the release's `manifest.json`. It checks the triple count, that studies and
   publications are present, the provenance values, the API (`/`, `/products`, `/product`, `/docs`, that links carry `/api`),
   and the UI (redirect, SPARQL address). Run it after every deploy.
2. **CI check on the graph:** `build.yml` starts the freshly built QLever image and compares its triple count with the manifest of the
   release. The build fails on a mismatch.
3. **Triples validation (workstation, in `CDC_es_analysis`):** `bin/validate_publications_skgif.py` converts the publications JSON-LD
   in strict mode against the official SKG-IF context and fails if a property is dropped. `notebooks/generate_skg_if.ipynb` and
   `shapes/skg_it.ttl` validate the converted studies with SHACL.
4. **Refresh test (by hand):** with the local stack running, put the triples of the release in `data/triples/`, add a line to one
   file, `docker compose restart qlever`: the triple count goes up by one. Add a line that is not a valid triple: the log says
   "rebuild FAILED, keeping the existing index" and the count stays.
5. **Manual checks that matter:** open the UI, run an example query, open `/api/docs` and try a filter.

Not covered: the API logic (filters, paging) has no automated test, and a pull request does **not** build the images, so a broken
Dockerfile is only found after the merge to `main`. Run `docker compose build` before you open a pull request that touches
`docker/` or the workflows.

---

## Data and triples

### Where the triples are
The triples of each data version are a **GitHub release** of this repository, named `data-<date>` (marked as pre-release):

https://github.com/cessda/cessda.cdc.skg-if.graph/releases (current: `data-20261211`, see `data/TRIPLES_RELEASE`)

| Asset | What it is |
|---|---|
| `triples-<date>.tar.gz` | three N-Triples files: `harvested_records.nt` (studies), `publications.nt` (publications and software), `study_sameas.nt` (links to the registered w3id IRIs) |
| `manifest.json` | `triples`, `studies` and `publication_products` counts the build is checked against |

To look at the triples directly:
```bash
curl -L -O https://github.com/cessda/cessda.cdc.skg-if.graph/releases/download/data-20261211/triples-20261211.tar.gz
tar -xzf triples-20261211.tar.gz && head -3 publications.nt
```
Current release: 2,284,272 triples, 22,112 studies, 20,635 publication and software products (20,631 literature, 4 software).

### How they are made (on a workstation, outside this repository)
In the parent project `CDC_es_analysis` (not under version control at the moment):
```bash
bin/package_triples.sh <date> OUT/<run>/ALL_publications.jsonld [--reuse]
```
1. `harvested_records/*.xml` (DDI 2.5, one file per study) → `harvested_records.nt` with the converter in this repository:
   `uv run python src/cessda_cdc_skg_if_graph/rdf_generator/ddi25_to_skg_if.py ../harvested_records ./out nt`
2. the publications JSON-LD (from `bin/export_publications_skgif.py`: catalogue publications + ScholeXplorer + OpenCitations,
   merged and filtered) → `publications.nt`, strict SKG-IF validation on the way
3. `bin/make_study_sameas.py` → `study_sameas.nt`
4. the archive and the manifest.

### What is in the graph
- **Studies** are `fabio:Work` with `dcterms:title`/`abstract`, identifiers (`datacite:hasIdentifier`, scheme DOI, URL, ROR, ORCID, ...),
  authors as `pro:RoleInTime` → `foaf:Agent`/`foaf:Organization`, subject terms, access policies.
- **Publications and software** are also `fabio:Work` (`fabio:ScholarlyWork`, `fabio:Software`), told apart from studies by
  `cdc:study_links`. They carry `cdc:kind` (literature | software), `cdc:provenance`, `cdc:sources`, `cdc:publication_subtype`,
  `cdc:publication_year`, `cdc:venue`, `dcterms:title` or the free-text `cdc:citation_text`.
- **Study-publication links** are nodes (`cdc:study_links`): `cdc:study`, `cdc:subject`, `cdc:relation`, `cdc:scholix_relation`,
  `cdc:sources`, `cdc:provenance`.
- **Provenance** says where a publication was found: `catalogue-only`, `external-only` (ScholeXplorer / OpenCitations) or `both`.
  It is on the publication and on every link (a pair found in both is `both`).
- The `cdc:` namespace (`https://datacatalogue.cessda.eu/ns/cdc#`) is a **placeholder** for fields outside the SKG-IF spec.

The 33 example queries in the UI cover all of this (studies, authors, publications by title or study DOI, provenance, software,
registered IRIs). Start there.

---

## Git workflow: staging and production

`main` is what gets deployed. Nothing is built on a push to a branch.

### Change code or configuration
```bash
git switch main && git pull
git switch -c feature/<short-description>
# edit, then test locally (docker compose build / up, deploy/smoke-test.sh local ...)
git add <files> && git commit -m "<what and why>"
git push -u origin feature/<short-description>
```
Open a **pull request** into `main` on GitHub and get it reviewed. **Merging it deploys to staging:**
1. `build.yml` runs: downloads the triples release named in `data/TRIPLES_RELEASE`, builds the three images, checks the triple count
   against the manifest, pushes `:staging` and `:sha-<commit>` to GHCR (a few minutes; see the Actions tab).
2. Watchtower on the host recreates the staging containers within about 2 minutes.
3. Verify: `deploy/smoke-test.sh https://graph-staging.skg-if.cessda.eu <expected-triples>`, then open the UI.

### Update the data
```bash
# workstation: make the archive, then publish it as a pre-release on GitHub
bin/package_triples.sh <date> OUT/<run>/ALL_publications.jsonld
#   GitHub, Releases, new release: tag data-<date>, attach triples-<date>.tar.gz and manifest.json, mark as pre-release
echo data-<date> > data/TRIPLES_RELEASE              # in this repo, on a branch, then PR and merge as above
```
The new graph reaches staging with that merge.

### Release to production
1. In staging everything checks out. If the version changes, update `VERSION` (a pull request).
2. GitHub, Releases, new release: tag `v<VERSION>` (must equal `VERSION`), target `main`. `release.yml` re-tags the images of that commit as
   `:v<VERSION>` and `:latest`. **No rebuild:** production gets exactly what ran on staging.
3. On the host: `cd /srv/apps/cdc-graph && ./deploy.sh v<VERSION>`, then `deploy/smoke-test.sh https://graph.skg-if.cessda.eu <expected-triples>`.

**Rollback:** `./deploy.sh <previous tag>` (the previous graph comes back with the previous image).

---

## Deployment on the host

Files for the docker host (docker-caddy) are in `deploy/`: a compose file per environment (`cdc-graph` = production,
`cdc-graph-staging`), `deploy.sh`, `Caddyfile.snippet`, and `host-doc.md` (the text for the host documentation: design notes, first-time
rollout, update cheatsheets, triage table). Public layout per environment: `/` UI, `/sparql` SPARQL, `/api` API; no published ports,
Caddy is the only ingress.

Per environment, once: DNS for the hostname; `docker network create cdc-graph-net` (staging: `cdc-graph-staging-net`);
`/srv/apps/<stack>/` with the compose file and a `.env` containing `ACCESS_TOKEN=<long random secret>`; the GHCR packages must be
readable by the host (make them public or grant read access); attach Caddy to the network (in both places of its compose file), add
the block of `Caddyfile.snippet`, `docker compose up -d` in `/srv/caddy` and reload Caddy. Details and verification commands are in
`deploy/host-doc.md`.

---

## Things to know

- **Secrets:** `ACCESS_TOKEN` is printed in QLever's own log, so treat the container logs as sensitive. Never commit `.env`. Use a different
  token for staging and production.
- **`SPARQL_PUBLIC_URL`** has to work from the browser, not from inside Docker. Wrong value = the UI loads but queries fail with
  "Cannot reach ...".
- **The SPARQL endpoint is public and read-only.** Heavy queries are limited by the 30 s timeout, `QLEVER_MEMORY_MAX` and the container
  limits. The UI has no login.
- **Publications have no structured authors.** Authors exist for studies (and sometimes with ORCID). For publications only the free-text
  `cdc:citation_text` (catalogue records) contains names; example queries 30, 32 and 33 show the options.
- **Numbers change when the data is regenerated.** `harvested_records/` has 29,026 XML files, but the graph holds 22,112 studies (the
  converter only keeps records it can parse). Counts in this README are those of release `data-20261211`.
- **The helper scripts for the triples** (`package_triples.sh`, `make_study_sameas.py`, `export_publications_skgif.py`,
  `validate_publications_skgif.py`) live in `CDC_es_analysis/bin`, which is not in version control yet. Whoever regenerates the data needs them.
- **Base images are pinned by digest** (`docker/qlever/Dockerfile`, `docker/ui/Dockerfile`). An index only loads with the QLever version
  that built it, so a bump rebuilds the index: change the digest, build locally, run the smoke test, then open a pull request.
- **The UI page loads jQuery and Bootstrap from public CDNs**; the browser needs internet access.
- **The registered literature and software IRIs** (`w3id.org/cessda/cessda_product_literature_<id>`) redirect to a service that does not
  serve them yet. Only the study IRIs resolve (to the catalogue).
- **The first build after a merge can fail for reasons outside the code:** the data release in `data/TRIPLES_RELEASE` is missing, or the
  organisation restricts what the workflow may push to GHCR.

---

## Review checklist

For someone reviewing a change or the setup:
1. Run the [Quick start](#quick-start-local) with the triples from the release and the smoke test: it should end with `ALL CHECKS PASSED`.
2. Open the UI, run examples 8 (publications per provenance), 17 (studies confirmed by both sources) and 31 (publications of a study DOI).
3. Read `docker/qlever/entrypoint.sh` (start and refresh logic), `deploy/cdc-graph/docker-compose.yml` (limits, networks, no published ports)
   and `.github/workflows/build.yml` (what is checked before an image is pushed).
4. Check `docker/ui/Qleverfile-ui.yml` changes: every query runs and carries its prefixes.
5. For a data update: the release assets, `manifest.json` counts (`triples`, `studies`, `publication_products`) and the new
   `data/TRIPLES_RELEASE` line.

---

## Appendix: manual steps without docker compose

Convert the DDI XML yourself (needs `uv sync`; the file names must be hex, e.g. `7e3c6fee….xml`):
```bash
uv run python src/cessda_cdc_skg_if_graph/rdf_generator/ddi25_to_skg_if.py ../harvested_records ./out nt
```
Output: `out/harvested_records.nt`. Use `json-ld` instead of `nt` for per-record JSON-LD files, and a last argument for a limit
(`./out json-ld 10`). The `notebooks/generate_skg_if.ipynb` notebook does the same and validates the output with SHACL.

Run QLever with the [qlever](https://github.com/ad-freiburg/qlever-control) command-line tool (`uv tool install qlever`) instead of the
images: make a directory next to this repository, put the `.nt` files in it, write a `Qleverfile` (name `cdc-skg-if`, port 7019,
`INPUT_FILES = harvested_records.nt publications.nt study_sameas.nt`, `SYSTEM = docker`), then `qlever index`, `qlever start`,
`qlever stop`, and `qlever ui` for the UI. The images in this repository replace that setup; it is only useful to experiment with
QLever settings.
