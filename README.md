# CDC SKG-IF Graph 

An SKG-IF ontology representation of the CESSDA Data Catalogue metadata.

---

## Install
```
uv sync
```

## Directory layout
The commands below assume this layout, with this repo next to the harvested records and a QLever working directory:
```
CDC_es_analysis/
├── harvested_records/            # DDI 2.5 XML files, one per study, named <64-char-hex-id>.xml
├── cessda.cdc.skg-if.graph/      # this repo
└── qlever/                       # QLever Qleverfile, index and server log
```

## Generate triples
Put the harvested DDI 2.5 XML files in `../harvested_records` (file names must be hex, e.g. `7e3c6fee….xml`).

Convert them to N-Triples (the `nt` argument; use `json-ld` for per-record JSON-LD files):
```
uv run python src/cessda_cdc_skg_if_graph/rdf_generator/ddi25_to_skg_if.py ../harvested_records ./out nt
```
Output: `out/harvested_records.nt`. To try a few records first, add a limit as a last argument, e.g. `./out json-ld 10`.

The 'generate_skg_if' notebook does the same and also validates the JSON-LD output with SHACL (`shapes/skg_it.ttl`).

## Publications (not yet in the graph)
The generated graph contains no publications: the harvested DDI XML has no publication
elements and `ddi25_to_skg_if.py` does not map them. Publications found in the catalogue and
via OpenAIRE ScholeXplorer / OpenCitations are exported separately as SKG-IF JSON-LD by the
`bin/export_publications_skgif.py` script in the parent project (`CDC_es_analysis`, see its README):

```
../OUT/<date>/ALL_publications.jsonld      # all publishers, deduplicated (e.g. ../OUT/20261014/)
../OUT/<date>/<PUBLISHER>_publications.jsonld
```

Each publication is a `product` (literature) and lists the CDC study ids it is connected to
under `cdc:study_links`. Those ids equal the study `Work` IRIs in this graph
(`https://w3id.org/skg-if/ontology/<64-hex id>`). How to connect them is up to the graph
maintainer. The `cdc:` namespace used for non-spec fields is a placeholder.

## Index triples to QLever (Docker)
Requires Docker and the [qlever](https://github.com/ad-freiburg/qlever-control) tool:
```
uv tool install qlever
```

Create the QLever working directory next to this repo and link the triples into it. Docker only mounts the current directory, so the `.nt` file must be inside it:
```
mkdir ../qlever
ln out/harvested_records.nt ../qlever/harvested_records.nt
```

Create `../qlever/Qleverfile` (the port must stay 7019, the API expects it):
```
[data]
NAME = cdc-skg-if
DESCRIPTION = CESSDA Data Catalogue as SKG-IF RDF

[index]
INPUT_FILES = harvested_records.nt
CAT_INPUT_FILES = cat ${INPUT_FILES}
SETTINGS_JSON = { "num-triples-per-batch": 1000000 }

[server]
PORT = 7019
ACCESS_TOKEN = ${data:NAME}
MEMORY_FOR_QUERIES = 4G

[runtime]
SYSTEM = docker
IMAGE = docker.io/adfreiburg/qlever:latest

[ui]
UI_CONFIG = default
```

Build the index and start the server:
```
cd ../qlever
qlever index
qlever start
```

Check that the server answers (should return the triple count, 1578324 for the current harvest):
```
curl -s http://localhost:7019 --data-urlencode "query=SELECT (COUNT(*) AS ?n) WHERE {?s ?p ?o}" -H "Accept: text/csv"
```

Stop the server with `qlever stop` (run in `../qlever`). The index persists, so after a restart only `qlever start` is needed. Re-run `qlever index` whenever the `.nt` file is regenerated.

## API
Ensure triples have been indexed to Qlever server and server has been started (see above). Then, from this repo:
```
uv run uvicorn src.cessda_cdc_skg_if_graph.qlever_api.api:app --reload --log-level debug
```

### Products
```
curl http://localhost:8000/products
```

### Single Product by CDC id (7e3c6fee8b0086785724ab698588433727629380e2ee04b7da1d34d94a0a82e4 in this example)
```
curl http://localhost:8000/product?file_id=7e3c6fee8b0086785724ab698588433727629380e2ee04b7da1d34d94a0a82e4
```

## API filters

### Study by identifier such as DOI (10.60686/t-fsd3217 in this example)
```
curl http://localhost:8000/products?filter=identifiers.id:10.60686%2Ft-fsd3217&page=1&page_size=10
```

### Studies with DOI
```
curl http://localhost:8000/products?filter=identifiers.scheme:doi&page=1&page_size=10
```

### By author name (Statistics Finland in this example)
```
curl http://localhost:8000/products?filter=contributions.by.name:statistics%20finland&page=1&page_size=10
```

### At least one author has ORCID
```
curl http://localhost:8000/products?filter=contributions.by.identifiers.scheme:orcid&page=1&page_size=10
```

### At least one author or author's organization has ROR
```
curl http://localhost:8000/products?filter=contributions.by.identifiers.scheme:ror&page=1&page_size=10
```

### Search from title and abstracts (health in this example)
```
curl http://localhost:8000/products?filter=search.title_abstract:health&page=1&page_size=10
```

### By CESSDA topic Economics
```
curl http://localhost:8000/products?filter=topics.cessda.id:economics&page=1&page_size=10
```

## Docker: QLever + UI + API as images
Three images, built from this repo and pushed to GHCR by CI: `cdc-skg-if-graph-qlever` (QLever with the graph baked in),
`cdc-skg-if-graph-ui` (QLever UI with our backend, prefixes and example queries), `cdc-skg-if-graph-api` (this API).
The graph is part of the QLever image, so staging and production run exactly the graph that was tested.

### 1. Make the triples archive (on the workstation, in `CDC_es_analysis`)
```
bin/package_triples.sh 20261211 OUT/20261014/ALL_publications.jsonld
```
It converts the harvested XML (skip with `--reuse` when `out/harvested_records.nt` is current), turns the publications
JSON-LD into N-Triples, adds the `owl:sameAs` links to the registered w3id IRIs, and writes
`OUT/triples-20261211/triples-20261211.tar.gz` and `manifest.json` (triple, study and publication counts).

### 2. Publish it and build
```
gh release create data-20261211 OUT/triples-20261211/triples-20261211.tar.gz OUT/triples-20261211/manifest.json \
   --repo cessda/cessda.cdc.skg-if.graph --title "Triples 20261211"
echo data-20261211 > data/TRIPLES_RELEASE      # in this repo, then PR and merge to main
```
A merge to `main` runs `.github/workflows/build.yml`: it downloads that release, builds the QLever image, checks that the
loaded graph has exactly the manifest's triple count, and pushes all three images as `:staging` and `:sha-<commit>`.
Staging (Watchtower) picks `:staging` up within minutes. To ship to production publish a GitHub release `v<VERSION>`
(`VERSION` file must match): `release.yml` re-tags the images of that commit as `:v<VERSION>` and `:latest`, nothing is
rebuilt. Then on the host: `cd /srv/apps/cdc-graph && ./deploy.sh v<VERSION>` (rollback: the previous tag).

### 3. Run locally
```
mkdir -p data && cp /path/to/triples-20261211.tar.gz data/triples.tar.gz       # the build needs it
docker compose up --build        # UI http://localhost:8176  SPARQL http://localhost:7019  API http://localhost:8000
```
Restart to refresh without rebuilding the image: put the `.nt` files in `data/triples/` and run
`docker compose restart qlever`. If they differ from what the image was built from, the index is rebuilt at start; a
failed rebuild keeps the old index. `ACCESS_TOKEN` (default `dev-token-change-me`) protects QLever's admin commands.
Ports can be changed with `QLEVER_PORT`, `UI_PORT`, `API_PORT`.

### 4. The docker host (docker-caddy)
Files for the host are in `deploy/`: a compose file per environment (`cdc-graph` = production, `cdc-graph-staging`),
`deploy.sh`, and `Caddyfile.snippet`. Public layout per environment: `/` UI, `/sparql` SPARQL endpoint, `/api` API.
One-time setup per environment (production shown):
```
dig +short graph.skg-if.cessda.eu                # DNS must resolve to the floating IP first
docker network create cdc-graph-net              # staging: cdc-graph-staging-net
sudo mkdir -p /srv/apps/cdc-graph && sudo chown debian:debian /srv/apps/cdc-graph
# copy deploy/cdc-graph/docker-compose.yml and deploy/deploy.sh there; create .env:
#   ACCESS_TOKEN=<long random secret>             (never commit it; QLever prints it in its own log)
# grant the host's GHCR token read access to the three new packages (a 403 on pull is the tell)
cd /srv/apps/cdc-graph && ./deploy.sh v0.1.0      # staging: docker compose up -d
# attach Caddy to the network in BOTH places of /srv/caddy/docker-compose.yml, add the blocks of Caddyfile.snippet, then:
cd /srv/caddy && docker compose up -d && docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile
docker exec caddy getent hosts cdc-graph-qlever-prod cdc-graph-ui-prod cdc-graph-api-prod   # must resolve, else 502
curl -s -G https://graph.skg-if.cessda.eu/sparql --data-urlencode 'query=SELECT (COUNT(*) AS ?n) WHERE {?s ?p ?o}'
curl -s https://graph.skg-if.cessda.eu/api/products?page_size=1
```
Memory: QLever runs with `QLEVER_MEMORY_MAX=2G` and a 3 GB container limit by default; set both in `.env` after checking the
host's RAM (the host is shared with other apps).
