import json
import os
import re
from pathlib import Path

import requests
from pyld import jsonld
from rdflib import Graph

from cessda_cdc_skg_if_graph.rdf_generator.ddi25_to_skg_if import _JSON_LD_FRAME, _build_context

QLEVER_URL = os.environ.get("QLEVER_URL", "http://localhost:7019")

_FILE_ID_RE = re.compile(r'^[0-9a-f]{64}$')

_SUPPORTED_FILTERS = {"search.title_abstract", "contributions.by.identifiers.scheme", "contributions.by.name", "identifiers.id", "identifiers.scheme", "topics.cessda.id"}

_SCHEME_RE = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_-]*$')
_CESSDA_TOPIC_BASE = "https://vocabularies.cessda.eu/vocabulary/TopicClassification?v=4.2.3#"


def _escape_sparql_string(value: str) -> str:
    """Escape a value for safe embedding in a SPARQL string literal."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _build_filter_clause(filter_str: str | None) -> str:
    """Return a SPARQL triple-pattern block for the given filter, or empty string."""
    if not filter_str:
        return ""
    if filter_str.startswith("identifiers.id:"):
        value = filter_str[len("identifiers.id:"):]
        escaped = _escape_sparql_string(value)
        return (
            "?work datacite:hasIdentifier ?_filterId .\n"
            "    ?_filterId literal:hasLiteralValue ?_filterIdValue .\n"
            f'    FILTER(LCASE(STR(?_filterIdValue)) = LCASE("{escaped}"))'
        )
    if filter_str.startswith("identifiers.scheme:"):
        scheme = filter_str[len("identifiers.scheme:"):]
        if not _SCHEME_RE.match(scheme):
            raise ValueError(f"Invalid identifier scheme: {scheme!r}")
        return (
            "?work datacite:hasIdentifier ?_filterId .\n"
            f"    ?_filterId datacite:usesIdentifierScheme datacite:{scheme.lower()} ."
        )
    if filter_str.startswith("contributions.by.identifiers.scheme:"):
        scheme = filter_str[len("contributions.by.identifiers.scheme:"):]
        if not _SCHEME_RE.match(scheme):
            raise ValueError(f"Invalid identifier scheme: {scheme!r}")
        s = scheme.lower()
        return (
            "{\n"
            "        ?work pro:isRelatedToRoleInTime ?_filterContrib .\n"
            "        ?_filterContrib pro:isHeldBy ?_filterAgent .\n"
            "        ?_filterAgent datacite:hasIdentifier ?_filterAgentId .\n"
            f"        ?_filterAgentId datacite:usesIdentifierScheme datacite:{s} .\n"
            "    } UNION {\n"
            "        ?work pro:isRelatedToRoleInTime ?_filterContrib .\n"
            "        ?_filterContrib pro:relatesToOrganization ?_filterAffOrg .\n"
            "        ?_filterAffOrg datacite:hasIdentifier ?_filterAffOrgId .\n"
            f"        ?_filterAffOrgId datacite:usesIdentifierScheme datacite:{s} .\n"
            "    }"
        )
    if filter_str.startswith("contributions.by.name:"):
        value = filter_str[len("contributions.by.name:"):]
        escaped = _escape_sparql_string(value)
        return (
            "?work pro:isRelatedToRoleInTime ?_filterContrib .\n"
            "    ?_filterContrib pro:isHeldBy ?_filterAgent .\n"
            "    ?_filterAgent foaf:name ?_filterAgentName .\n"
            f'    FILTER(LCASE(STR(?_filterAgentName)) = LCASE("{escaped}"))'
        )
    if filter_str.startswith("search.title_abstract:"):
        value = filter_str[len("search.title_abstract:"):]
        escaped = _escape_sparql_string(value.lower())
        return (
            "{\n"
            "        ?work dcterms:title ?_filterTitleAbstract .\n"
            f'        FILTER(CONTAINS(LCASE(STR(?_filterTitleAbstract)), "{escaped}"))\n'
            "    } UNION {\n"
            "        ?work dcterms:abstract ?_filterTitleAbstract .\n"
            f'        FILTER(CONTAINS(LCASE(STR(?_filterTitleAbstract)), "{escaped}"))\n'
            "    }"
        )
    if filter_str.startswith("topics.cessda.id:"):
        value = filter_str[len("topics.cessda.id:"):]
        escaped = _escape_sparql_string(_CESSDA_TOPIC_BASE + value)
        return (
            "?work bido:holdsBibliometricDataInTime ?_filterBdt .\n"
            "    ?_filterBdt bido:withBibliometricData ?_filterTopic .\n"
            "    ?_filterTopic a fabio:SubjectTerm .\n"
            "    ?_filterTopic datacite:hasIdentifier ?_filterTopicId .\n"
            "    ?_filterTopicId literal:hasLiteralValue ?_filterTopicIdValue .\n"
            f'    FILTER(LCASE(STR(?_filterTopicIdValue)) = LCASE("{escaped}"))'
        )
    field = filter_str.split(":")[0]
    raise ValueError(f"Unsupported filter field: {field!r}. Supported: {sorted(_SUPPORTED_FILTERS)}")

BASE_DIR = Path(__file__).resolve().parent
QUERY_PATH = f"{BASE_DIR}/sparql_query/"


def product(file_id: str) -> dict:
    """
    Returns the fabio:Work (skg-if Research Product) which has as one of its identifiers the given file_id
    """
    if not _FILE_ID_RE.match(file_id):
        raise ValueError(f"Invalid file_id: {file_id!r}")

    # Read the SPARQL query from file
    with open(f"{QUERY_PATH}product.rq", "r") as file:
        sparql_query: str = file.read().replace("$FILE_ID", file_id)

    # Invoking Qlever DB
    response = requests.post(
        QLEVER_URL,
        data={"query": sparql_query},
        headers={"Accept": "text/turtle"},
    )
    response.raise_for_status()

    g = Graph()
    g.parse(data=response.content, format="turtle")

    if len(g) == 0:
        return {}

    flat = json.loads(g.serialize(format="json-ld", ensure_ascii=False))
    frame = {"@context": _build_context(), **_JSON_LD_FRAME}
    return jsonld.frame(flat, frame)


def products_count(filter_str: str | None = None) -> int:
    """Return total number of fabio:Works matching the optional filter."""
    with open(f"{QUERY_PATH}products_count.rq", "r") as file:
        sparql_query: str = file.read()

    filter_clause = _build_filter_clause(filter_str)
    sparql_query = sparql_query.replace("$FILTER_CLAUSE", filter_clause)

    response = requests.post(
        QLEVER_URL,
        data={"query": sparql_query},
        headers={"Accept": "application/sparql-results+json"},
    )
    response.raise_for_status()

    bindings = response.json()["results"]["bindings"]
    if not bindings:
        return 0
    return int(bindings[0]["total"]["value"])


def products(filter_str: str | None = None, page: int = 1, page_size: int = 10) -> list[dict]:
    """
    Returns fabio:Works (skg-if Research Products) with optional filter and pagination.
    """
    with open(f"{QUERY_PATH}products.rq", "r") as file:
        sparql_query: str = file.read()

    filter_clause = _build_filter_clause(filter_str)
    offset = (page - 1) * page_size
    sparql_query = (
        sparql_query
        .replace("$FILTER_CLAUSE", filter_clause)
        .replace("$LIMIT", str(page_size))
        .replace("$OFFSET", str(offset))
    )

    response = requests.post(
        QLEVER_URL,
        data={"query": sparql_query},
        headers={"Accept": "application/sparql-results+json"},
    )
    response.raise_for_status()

    response_json = response.json()
    query_result_bindings = response_json["results"]["bindings"]

    graphs = []
    context = None
    for binding in query_result_bindings:
        file_id = binding["fileId"]["value"]
        result = product(file_id)
        if result:
            if context is None:
                context = result.pop("@context", None)
            else:
                result.pop("@context", None)
            graphs.extend(result.get("@graph", [result]))
    if not graphs:
        return []
    return [{"@context": context, "@graph": graphs}]