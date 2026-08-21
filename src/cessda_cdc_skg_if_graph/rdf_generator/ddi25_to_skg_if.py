#!/usr/bin/env python3
"""Parse DDI 2.5 XML files and convert to SKG-IF Research Product triples.

Usage:
    python -m cessda_cdc_skg_if_graph.rdf_generator.ddi25_to_skg_if <path/to/ddi_file_or_dir>

Reads DDI-Codebook 2.5 XML via DDI25RecordParser, maps each Study record to a
SKG-IF fabio:Work using the Pydantic model, and prints JSON-LD to stdout.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Annotated
from xml.etree import ElementTree as ET

from dartfx.rdf.pydantic import RdfProperty
from kuha_common.document_store.mappings.ddi.codebook import DDI25RecordParser
from kuha_common.document_store.records import Study
from pyld import jsonld
from rdflib import SKOS, Graph, Literal, URIRef

from cessda_cdc_skg_if_graph.rdf_generator.skg_if_model import (
    DATACITE,
    PRO,
    Agent,
    BibliometricDataInTime,
    DataService,
    Expression,
    ExpressionCollection,
    FundingAgency,
    Grant,
    Identifier,
    Organization,
    Policy,
    RoleInTime,
    SubjectTerm,
    Work,
)


class _Organization(Organization):
    """Organization extended with datacite:hasIdentifier (absent from generated model)."""

    hasIdentifier: Annotated[list[Identifier | URIRef] | None, RdfProperty(DATACITE.hasIdentifier)] = None


_Organization.model_rebuild(
    _types_namespace={"Annotated": Annotated, "Identifier": Identifier, "URIRef": URIRef},
)


class _FundingAgency(FundingAgency):
    """FundingAgency extended with skos:altLabel (absent from generated model)."""

    altLabel: Annotated[list[str | Literal] | None, RdfProperty(SKOS.altLabel)] = None


_FundingAgency.model_rebuild(
    _types_namespace={"Annotated": Annotated, "Literal": Literal},
)

# ── Identifier scheme URIs ────────────────────────────────────────────────────

DATACITE_LOCAL = URIRef(str(DATACITE) + "local-resource-identifier-scheme")
DATACITE_DOI = URIRef(str(DATACITE) + "doi")
DATACITE_ORCID = URIRef(str(DATACITE) + "orcid")
DATACITE_ROR = URIRef(str(DATACITE) + "ror")
DATACITE_URL = URIRef(str(DATACITE) + "url")
DATACITE_URN = URIRef(str(DATACITE) + "urn")

PRO_AUTHOR = URIRef(str(PRO) + "author")

# Fixed CESSDA venue attached to every realization
_CESSDA_VENUE = ExpressionCollection(
    title=[Literal("Consortium of European Social Science Data Archives", lang="en")],
    hasAcronym=["CESSDA"],
    hasIdentifier=[Identifier(usesIdentifierScheme=DATACITE_ROR, hasLiteralValue="02wg9xc72")],
)

# COAR Access Rights <http://purl.org/coar/access_right/>
COAR_OPEN = URIRef("http://purl.org/coar/access_right/c_abf2")
COAR_RESTRICTED = URIRef("http://purl.org/coar/access_right/c_16ec")
COAR_EMBARGOED = URIRef("http://purl.org/coar/access_right/c_f1cf")
COAR_METADATA_ONLY = URIRef("http://purl.org/coar/access_right/c_14cb")

# DDI identifier agency → datacite scheme
_AGENCY_SCHEME: dict[str, URIRef] = {
    "DOI": DATACITE_DOI,
    "URN": DATACITE_URN,
}

# URN prefix that identifies CESSDA topic classification vocabURIs in DDI XML
_CESSDA_TOPIC_URN_BASE = "https://vocabularies.cessda.eu/urn/urn:ddi:int.cessda.cv:TopicClassification"
_CESSDA_TOPIC_VOCAB_BASE = "https://vocabularies.cessda.eu/vocabulary/TopicClassification"


def _load_cessda_topic_labels() -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """Parse CESSDA topic SKOS RDF and return ({lang: {label_lower: concept_uri}}, {concept_uri: {lang: label}})."""
    rdf_dir = Path(__file__).parents[2] / "ontologies" / "cessda-topics"
    rdf_files = sorted(rdf_dir.glob("*.rdf"))
    if not rdf_files:
        return {}, {}
    g = Graph()
    g.parse(str(rdf_files[-1]), format="xml")
    by_lang: dict[str, dict[str, str]] = defaultdict(dict)
    by_uri: dict[str, dict[str, str]] = defaultdict(dict)
    for concept, _, label in g.triples((None, SKOS.prefLabel, None)):
        if isinstance(label, Literal) and label.language:
            by_lang[label.language][str(label).lower()] = str(concept)
            by_uri[str(concept)][label.language] = str(label)
    return dict(by_lang), dict(by_uri)


# built once at import time
_CESSDA_TOPIC_LABELS: dict[str, dict[str, str]]
_CESSDA_TOPIC_URI_LABELS: dict[str, dict[str, str]]
_CESSDA_TOPIC_LABELS, _CESSDA_TOPIC_URI_LABELS = _load_cessda_topic_labels()


def _resolve_cessda_topic_uri(lang_labels: list[tuple[str, str]]) -> str | None:
    """Return the canonical CESSDA concept URI matching the given labels, English preferred."""
    labels_by_lang = {lang: label for lang, label in lang_labels}
    for lang in ("en", *[l for l in labels_by_lang if l != "en"]):
        label = labels_by_lang.get(lang, "")
        uri = _CESSDA_TOPIC_LABELS.get(lang, {}).get(label.lower())
        if uri:
            return uri
    return None


# ── Helpers ───────────────────────────────────────────────────────────────────


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d", "%Y"):
        try:
            return datetime.strptime(value, fmt)  # noqa: DTZ007
        except ValueError:
            continue
    return None


def _iter_unique_lang_values(container) -> list[tuple[str, str]]:
    """Return deduplicated (lang, text) pairs from an ElementContainer."""
    seen: set[tuple[str, str]] = set()
    results: list[tuple[str, str]] = []
    for lang in container.get_available_languages():
        for val in container.iterate_values_for_language(lang):
            text = val.get_value()
            if text and (lang, text) not in seen:
                seen.add((lang, text))
                results.append((lang, text))
    return results


def _coar_action(restriction_text: str | None) -> URIRef:
    """Heuristic: map DDI restriction text to a COAR access right URI."""
    if not restriction_text:
        return COAR_RESTRICTED
    text = restriction_text.lower()
    if "(a)" in text or "open access" in text or "freely available" in text:
        return COAR_OPEN
    if "embargoed" in text or "embargo" in text:
        return COAR_EMBARGOED
    if "metadata only" in text or "no access" in text:
        return COAR_METADATA_ONLY
    return COAR_RESTRICTED


# ── Mapping functions ─────────────────────────────────────────────────────────


def _build_identifiers(study: Study) -> list[Identifier]:
    """Map DDI IDNo elements to datacite:Identifier objects (deduplicated)."""
    seen: set[tuple[str, str]] = set()
    result: list[Identifier] = []
    for lang in study.identifiers.get_available_languages():
        for val in study.identifiers.iterate_values_for_language(lang):
            value = val.get_value()
            agency = (val.attr_agency.get_value() or "").upper()
            key = (agency, value)
            if key in seen or not value:
                continue
            seen.add(key)
            scheme = _AGENCY_SCHEME.get(agency, DATACITE_LOCAL)
            result.append(Identifier(usesIdentifierScheme=scheme, hasLiteralValue=value))
    return result


def _build_topics(study: Study) -> list[BibliometricDataInTime]:
    """Map DDI topcClas elements to BibliometricDataInTime objects.

    Concepts are grouped by (vocab_uri, position-within-vocab) to align the
    same concept expressed in multiple languages into a single SubjectTerm.
    For CESSDA topic classifications the canonical concept URI from the
    bundled SKOS vocabulary is resolved via label lookup (English preferred).
    """
    # per_vocab[vocab_uri] = [(concept_id, lang, label), ...]  ordered by appearance
    # Empty-string key collects entries where no vocab URI was provided.
    per_vocab: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for lang in study.classifications.get_available_languages():
        for val in study.classifications.iterate_values_for_language(lang):
            vocab_uri = val.attr_uri.get_value()
            concept_id = val.get_value()
            label = val.attr_description.get_value()
            if label:
                per_vocab[vocab_uri or ""].append((concept_id, lang, label))

    result: list[BibliometricDataInTime] = []
    for vocab_uri, entries in per_vocab.items():
        no_vocab = not vocab_uri
        is_cessda = not no_vocab and (
            vocab_uri.startswith((_CESSDA_TOPIC_URN_BASE, _CESSDA_TOPIC_VOCAB_BASE))
        )

        # Bucket entries by per-language position to pair same concept across langs
        pos_counter: dict[str, int] = defaultdict(int)
        positions: dict[int, list[tuple[str, str]]] = defaultdict(list)
        for _concept_id, lang, label in entries:
            pos = pos_counter[lang]
            pos_counter[lang] += 1
            positions[pos].append((lang, label))

        for _pos, lang_labels in sorted(positions.items()):
            pref_labels = [Literal(label, lang=lang) for lang, label in lang_labels if label]
            if not pref_labels:
                continue
            if is_cessda or no_vocab:
                concept_uri = _resolve_cessda_topic_uri(lang_labels)
                if no_vocab and not concept_uri:
                    continue
                identifier_value = concept_uri if concept_uri else vocab_uri
                if concept_uri:
                    study_langs = {lang for lang, _ in lang_labels}
                    cessda_labels = _CESSDA_TOPIC_URI_LABELS.get(concept_uri, {})
                    if cessda_labels:
                        pref_labels = [Literal(label, lang=lang) for lang, label in cessda_labels.items() if lang in study_langs]
            else:
                identifier_value = vocab_uri
            term = SubjectTerm(
                prefLabel=pref_labels,
                hasIdentifier=[Identifier(usesIdentifierScheme=DATACITE_URL, hasLiteralValue=identifier_value)],
            )
            result.append(BibliometricDataInTime(withBibliometricData=term))
    return result


def _build_contributors(study: Study) -> list[RoleInTime]:
    """Map DDI AuthEnty elements to pro:RoleInTime objects.

    Authors that appear in multiple languages are deduplicated by name;
    the English entry is preferred when available.
    """
    # Collect PI data; English entries overwrite earlier languages for the same name.
    pi_by_name: dict[str, dict] = {}
    for lang in study.principal_investigators.get_available_languages():
        for val in study.principal_investigators.iterate_values_for_language(lang):
            name = val.get_value()
            if not name:
                continue
            if name not in pi_by_name or lang == "en":
                pi_by_name[name] = {
                    "name": name,
                    "org": val.attr_organization.get_value(),
                    "ext_link": val.attr_external_link.get_value(),
                    "ext_role": (val.attr_external_link_role.get_value() or "").upper(),
                    "ext_title": (val.attr_external_link_title.get_value() or "").upper(),
                }

    result: list[RoleInTime] = []
    for pi_data in pi_by_name.values():
        ext_role = pi_data["ext_role"]
        ext_title = pi_data["ext_title"]
        ext_link = pi_data["ext_link"]
        org_name = pi_data["org"]

        # Personal PID (e.g. ORCID) goes on the Agent
        agent_ids: list[Identifier] = []
        if ext_role == "PID" and ext_title == "ORCID" and ext_link:
            ext_link = ext_link.replace("https://orcid.org/", "")
            agent_ids.append(Identifier(usesIdentifierScheme=DATACITE_ORCID, hasLiteralValue=ext_link))

        agent = Agent(name=Literal(pi_data["name"]), hasIdentifier=agent_ids or None)

        # Affiliation PID (e.g. ROR) goes on the Organization
        org_ids: list[Identifier] = []
        if ext_role == "AFFILIATION-PID" and ext_title == "ROR" and ext_link:
            org_ids.append(Identifier(usesIdentifierScheme=DATACITE_ROR, hasLiteralValue=ext_link))

        org: _Organization | None = None
        if org_name:
            org = _Organization(altLabel=[Literal(org_name)], hasIdentifier=org_ids or None)

        result.append(RoleInTime(
            isHeldBy=agent,
            withRole=[PRO_AUTHOR],
            relatesToOrganization=[org] if org else None,
        ))
    return result


def _build_grants(study: Study) -> list[Grant]:
    """Map DDI grantNo elements to frapo:Grant objects (deduplicated)."""
    seen: set[tuple[str | None, str | None]] = set()
    result: list[Grant] = []
    for lang in study.grant_numbers.get_available_languages():
        for val in study.grant_numbers.iterate_values_for_language(lang):
            grant_number = val.get_value() or None
            agency_name = val.attr_agency.get_value() or None
            key = (agency_name, grant_number)
            if key in seen or (not grant_number and not agency_name):
                continue
            seen.add(key)
            funder = _FundingAgency(altLabel=[Literal(agency_name)] if agency_name else None)
            result.append(Grant(
                hasGrantNumber=grant_number,
                hasFundingAgency=funder,
            ))
    return result


def _build_expression(study: Study) -> Expression:
    """Build a fabio:Expression from distribution and collection metadata."""
    # dcterms:issued — first available distribution date
    issued: list[datetime] = []
    for lang in study.distribution_dates.get_available_languages():
        for val in study.distribution_dates.iterate_values_for_language(lang):
            dt = _parse_date(val.get_value())
            if dt:
                issued.append(dt)
                break
        if issued:
            break

    # fabio:hasDateCollected — deduplicated collection period dates
    seen_dates: set[datetime] = set()
    date_collected: list[datetime] = []
    for lang in study.collection_periods.get_available_languages():
        for val in study.collection_periods.iterate_values_for_language(lang):
            dt = _parse_date(val.get_value())
            if dt and dt not in seen_dates:
                seen_dates.add(dt)
                date_collected.append(dt)

    # dcat:accessService — built from the first distributor; English preferred
    access_service: DataService | None = None
    _dist_langs = study.distributors.get_available_languages()
    for lang in (["en"] + [l for l in _dist_langs if l != "en"]):
        for dist_val in study.distributors.iterate_values_for_language(lang):
            dist_name = dist_val.get_value()
            if not dist_name:
                continue

            # Service identifier from stdyDscr/distStmt/distrbtr URI attribute
            service_ids: list[Identifier] = []
            dist_uri = dist_val.attr_uri.get_value()
            if dist_uri:
                service_ids.append(Identifier(usesIdentifierScheme=DATACITE_URL, hasLiteralValue=dist_uri))

            # odrl:hasPolicy from access restriction text
            restriction: str | None = None
            for acc_val in study.data_access.iterate_values_for_language(lang):
                restriction = acc_val.get_value()
                break

            policy: Policy | None = None
            if restriction:
                policy = Policy(
                    description=restriction,
                    action=_coar_action(restriction),
                )

            access_service = DataService(
                name=Literal(dist_name, lang=lang),
                hasIdentifier=service_ids or None,
                hasPolicy=[policy] if policy else None,
            )
            break
        if access_service:
            break

    return Expression(
        issued=issued or None,
        hasDateCollected=date_collected or None,
        accessService=access_service,
        partOf=_CESSDA_VENUE,
    )


# ── Public API ────────────────────────────────────────────────────────────────


def study_to_work(study: Study, filename_stem: str | None = None) -> Work:
    """Convert a kuha_common Study record to a SKG-IF fabio:Work."""
    identifiers = _build_identifiers(study)
    titles = [
        Literal(text, lang=lang)
        for lang, text in (
            _iter_unique_lang_values(study.study_titles)
            + _iter_unique_lang_values(study.parallel_titles)
        )
    ]
    abstracts = [Literal(text, lang=lang) for lang, text in _iter_unique_lang_values(study.abstract)]

    return Work(
        id=filename_stem or None,
        hasIdentifier=identifiers or None,
        title=titles or None,
        abstract=abstracts or None,
        holdsBibliometricDataInTime=_build_topics(study) or None,
        isRelatedToRoleInTime=_build_contributors(study) or None,
        realization=[_build_expression(study)],
        isFundedBy=_build_grants(study) or None,
    )


def parse_ddi25_file(path: Path) -> list[Work]:
    """Parse a DDI 2.5 XML file and return a list of Work objects."""
    root = ET.parse(path).getroot()
    parser = DDI25RecordParser(root)
    return [study_to_work(study, path.stem) for study in parser.studies]


def parse_ddi25_dir(directory: Path) -> list[Work]:
    """Parse all DDI 2.5 XML files in *directory* and return Work objects."""
    works: list[Work] = []
    for xml_file in sorted(directory.glob("*.xml")):
        works.extend(parse_ddi25_file(xml_file))
    return works


# ── CLI ───────────────────────────────────────────────────────────────────────

_JSON_LD_FRAME = {
    "@type": "fabio:Work",
    "datacite:hasIdentifier": {"@type": "datacite:Identifier", "@embed": "@always"},
    "dcterms:title": {},
    "dcterms:abstract": {},
    "bido:holdsBibliometricDataInTime": {
        "@type": "bido:BibliometricDataInTime",
        "@embed": "@always",
        "bido:withBibliometricData": {
            "@type": "fabio:SubjectTerm",
            "@embed": "@always",
            "datacite:hasIdentifier": {"@type": "datacite:Identifier", "@embed": "@always"},
        },
    },
    "pro:isRelatedToRoleInTime": {
        "@type": "pro:RoleInTime",
        "@embed": "@always",
        "pro:isHeldBy": {
            "@type": "foaf:Agent",
            "@embed": "@always",
            "datacite:hasIdentifier": {"@type": "datacite:Identifier", "@embed": "@always"},
        },
        "pro:relatesToOrganization": {
            "@type": "foaf:Organization",
            "@embed": "@always",
            "datacite:hasIdentifier": {"@type": "datacite:Identifier", "@embed": "@always"},
        },
    },
    "frbr:realization": {
        "@type": "fabio:Expression",
        "@embed": "@always",
        "dcat:accessService": {
            "@type": "dcat:DataService",
            "@embed": "@always",
            "datacite:hasIdentifier": {"@type": "datacite:Identifier", "@embed": "@always"},
            "odrl:hasPolicy": {"@type": "odrl:Policy", "@embed": "@always"},
        },
        "frbr:partOf": {
            "@type": "fabio:ExpressionCollection",
            "@embed": "@always",
            "datacite:hasIdentifier": {"@type": "datacite:Identifier", "@embed": "@always"},
        },
    },
}


def _build_context() -> dict:
    context = {prefix: str(ns) for prefix, ns in Work.rdf_prefixes.items()}
    context.update({
        "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        "xsd": "http://www.w3.org/2001/XMLSchema#",
        "skg-o": "https://w3id.org/skg-if/ontology/",
        "foaf": "http://xmlns.com/foaf/0.1/",
    })
    return context


def _write_output_nt(works: Iterable[Work], out_path: Path) -> None:
    with out_path.open("w", encoding="utf-8") as f:
        for i, work in enumerate(works):
            g = Graph()
            g.parse(data=work.to_rdf(format="json-ld"), format="json-ld")
            f.write(g.serialize(format="nt"))
            if (i + 1) % 1000 == 0:
                f.flush()
    print(f"Written: {out_path}")


def _write_output(works: list[Work], out_path: Path, frame: dict) -> None:
    output = []
    for work in works:
        flat = json.loads(work.to_rdf(format="json-ld"))
        framed = jsonld.frame(flat, frame)
        output.append(framed)
    out_path.write_text(
        json.dumps(output if len(output) != 1 else output[0], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Written: {out_path}")


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("example_data/example_ddi_2_5")
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("example_data/example_skg_if")
    fmt = sys.argv[3] if len(sys.argv) > 3 else "json-ld"
    limit: int | None = int(sys.argv[4]) if len(sys.argv) > 4 else None

    out_dir.mkdir(parents=True, exist_ok=True)

    if target.is_dir():
        xml_files = sorted(target.glob("*.xml"), key=lambda p: int(p.stem, 16))
        if limit is not None:
            xml_files = xml_files[:limit]
        if fmt == "nt":
            def _iter_all_works():
                for count, xml_file in enumerate(xml_files, start=1):
                    print(f"{count}/{len(xml_files)}: {xml_file.name}")
                    yield from parse_ddi25_file(xml_file)
            _write_output_nt(_iter_all_works(), out_dir / (target.name + ".nt"))
        else:
            frame = {"@context": _build_context(), **_JSON_LD_FRAME}
            for count, xml_file in enumerate(xml_files, start=1):
                print(f"{count}/{len(xml_files)}: {xml_file.name}")
                works = parse_ddi25_file(xml_file)
                _write_output(works, out_dir / xml_file.with_suffix(".jsonld").name, frame)
    elif target.is_file():
        works = parse_ddi25_file(target)
        if fmt == "nt":
            _write_output_nt(works, out_dir / target.with_suffix(".nt").name)
        else:
            frame = {"@context": _build_context(), **_JSON_LD_FRAME}
            _write_output(works, out_dir / target.with_suffix(".jsonld").name, frame)
    else:
        print(f"Error: {target} is not a file or directory.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
