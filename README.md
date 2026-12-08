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
