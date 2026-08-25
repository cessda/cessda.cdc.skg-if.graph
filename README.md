# CDC SKG-IF Graph 

An SKG-IF ontology representation of the CESSDA Data Catalogue metadata.

---

## Install
```
uv sync
```

## Generate triples
Use 'generate_skg_if' notebook

## API
# API
Ensure triples have been indexed to Qlever server and server has been started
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
