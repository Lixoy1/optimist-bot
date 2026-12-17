"""Safe importer for the curated NOCTURNE registries into the existing Core v2 schema."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

CORE_FILES = ("manifest.json", "sources.json", "entities.json", "facts.json", "relations.json")
STATUSES = {"archive_record", "observed_api", "official", "confirmed", "community", "hypothesis", "disputed", "outdated"}


class KnowledgePackageError(ValueError):
    pass


def _load(root: Path, name: str) -> dict[str, Any]:
    path = root / name
    if not path.is_file():
        raise KnowledgePackageError(f"Missing package file: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise KnowledgePackageError(f"{name} must be a JSON object")
    return value


def load_package(path: str | Path) -> dict[str, Any]:
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise KnowledgePackageError("Package path must be an extracted directory with manifest.json and four JSON registries")
    return {name: _load(root, name) for name in CORE_FILES}


def _items(document: dict[str, Any]) -> list[dict[str, Any]]:
    items = document.get("items")
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise KnowledgePackageError("Registry document must contain an items array of objects")
    return items


def _unique(rows: list[dict[str, Any]], key: str, label: str, errors: list[str]) -> set[str]:
    values = [str(row.get(key) or "") for row in rows]
    if any(not value for value in values):
        errors.append(f"{label}: missing {key}")
    duplicates = sorted({value for value in values if value and values.count(value) > 1})
    if duplicates:
        errors.append(f"{label}: duplicate {key}: {duplicates[:8]}")
    return {value for value in values if value}


def validate_knowledge_package(path: str | Path) -> dict[str, Any]:
    docs = load_package(path)
    errors: list[str] = []
    sources, entities = _items(docs["sources.json"]), _items(docs["entities.json"])
    facts, relations = _items(docs["facts.json"]), _items(docs["relations.json"])
    source_ids = _unique(sources, "source_id", "sources", errors)
    entity_ids = _unique(entities, "entity_id", "entities", errors)
    _unique(facts, "fact_id", "facts", errors)
    _unique(relations, "relation_id", "relations", errors)
    fact_candidates = relation_candidates = 0

    for fact in facts:
        for sid in fact.get("source_ids", []) or []:
            if sid not in source_ids:
                errors.append(f"fact {fact.get('fact_id')}: unknown source {sid}")
        subject = fact.get("subject_entity_id")
        if not subject or subject not in entity_ids:
            fact_candidates += 1
        status = str(fact.get("status", "community")).lower()
        if status not in STATUSES:
            errors.append(f"fact {fact.get('fact_id')}: unsupported status {status}")

    for relation in relations:
        for sid in relation.get("source_ids", []) or []:
            if sid not in source_ids:
                errors.append(f"relation {relation.get('relation_id')}: unknown source {sid}")
        left = relation.get("from_resolution", {}).get("status") == "resolved" and relation.get("from_entity_id") in entity_ids
        right = relation.get("to_resolution", {}).get("status") == "resolved" and relation.get("to_entity_id") in entity_ids
        if not (left and right):
            relation_candidates += 1
        status = str(relation.get("status", "community")).lower()
        if status not in STATUSES:
            errors.append(f"relation {relation.get('relation_id')}: unsupported status {status}")

    manifest = docs["manifest.json"]
    counts = {"sources": len(sources), "entities": len(entities), "facts": len(facts), "relations": len(relations)}
    for key, actual in counts.items():
        if manifest.get(key) != actual:
            errors.append(f"manifest mismatch {key}: {manifest.get(key)} != {actual}")
    return {
        "ok": not errors, "package_path": str(Path(path)),
        "snapshot_date": manifest.get("snapshot_date"), **counts,
        "fact_candidates": fact_candidates, "relation_candidates": relation_candidates,
        "errors": errors,
        "warnings": [
            "The importer preserves the source status and confidence of every fact.",
            "URLs are not marked verified by import.",
            "Unresolved facts and relations are quarantined in knowledge_candidates_v2.",
            "No formula is made executable by this importer.",
        ],
    }


def _digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def import_knowledge_package(conn: sqlite3.Connection, path: str | Path, *, dry_run: bool = True) -> dict[str, Any]:
    report = validate_knowledge_package(path)
    if not report["ok"]:
        raise KnowledgePackageError("Package validation failed: " + "; ".join(report["errors"][:10]))
    if dry_run:
        return report

    docs = load_package(path)
    from .db import transaction
    from .fact_store import add_alias, add_evidence_snapshot, add_entity_snapshot, add_relation, register_entity, register_source, upsert_fact
    from .normalization import normalize_name, now_iso

    sources, entities = _items(docs["sources.json"]), _items(docs["entities.json"])
    facts, relations = _items(docs["facts.json"]), _items(docs["relations.json"])
    source_map = {str(x["source_id"]): x for x in sources}
    entity_ids = {str(x["entity_id"]) for x in entities}
    snapshot = str(docs["manifest.json"].get("snapshot_date") or now_iso())
    package_source = "src_nocturne_kb_snapshot"
    evidence_count = alias_count = facts_imported = relations_imported = 0

    with transaction(conn):
        register_source(conn, {
            "source_id": package_source, "source_type": "catalogue_snapshot",
            "title": f"NOCTURNE Knowledge Base snapshot {snapshot}", "url": None,
            "language": "ru/en", "publisher": "NOCTURNE",
            "url_status": "not_applicable", "access_status": "not_applicable",
            "retrieved_at": snapshot, "notes": "Import container only; record provenance remains attached to original source IDs.",
            "metadata": {"snapshot_date": snapshot},
        })
        for source in sources:
            sid = str(source["source_id"])
            register_source(conn, {
                "source_id": sid, "source_type": str(source.get("type") or "unknown"),
                "title": str(source.get("name") or sid), "url": source.get("url"),
                "language": source.get("language"), "publisher": source.get("publisher"),
                "url_status": source.get("url_status") if source.get("url_status") in {
                    "verified_opened", "search_snippet_only", "unverified", "unavailable", "not_applicable"
                } else ("unverified" if source.get("url") else "not_applicable"),
                "access_status": source.get("access_status") if source.get("access_status") in {
                    "public", "login_required", "private", "not_applicable", "unknown"
                } else "unknown",
                "retrieved_at": str(source.get("observed_at") or snapshot),
                "game_version": source.get("game_version"),
                "notes": str(source.get("notes") or ""), "metadata": source,
            })

        alias_owners: dict[str, set[str]] = {}
        for entity in entities:
            for alias in [entity.get("name"), entity.get("name_ru"), *(entity.get("aliases") or [])]:
                if isinstance(alias, str) and alias.strip():
                    alias_owners.setdefault(normalize_name(alias), set()).add(str(entity["entity_id"]))

        for entity in entities:
            eid = str(entity["entity_id"])
            name = str(entity.get("name") or eid)
            source_ids = [sid for sid in (entity.get("source_ids") or []) if sid in source_map]
            source_id = source_ids[0] if source_ids else package_source
            register_entity(
                conn, eid, str(entity.get("entity_type") or "unknown"), name,
                game_id=entity.get("game_id") or entity.get("id"),
                display_name=entity.get("name_ru") or name,
                language="multi" if entity.get("name_ru") else "en",
                metadata=entity,
            )
            for alias in [entity.get("name"), entity.get("name_ru"), *(entity.get("aliases") or [])]:
                if not isinstance(alias, str) or not alias.strip():
                    continue
                ambiguous = len(alias_owners.get(normalize_name(alias), set())) > 1
                add_alias(
                    conn, eid, alias,
                    language="ru" if alias == entity.get("name_ru") else "en",
                    alias_type="localized" if alias in {entity.get("name"), entity.get("name_ru")} else "historical_spelling",
                    resolution_status="unresolved" if ambiguous else "confirmed",
                    source_id=source_id if source_id != package_source else None,
                    confidence=0.5 if ambiguous else 0.95,
                )
                alias_count += 1
            add_entity_snapshot(
                conn, entity_id=eid, dataset_version=f"nocturne-kb-{snapshot}",
                source_id=source_id, record=entity, captured_at=snapshot,
                record_status="archive_record",
            )

        evidence_cache: dict[tuple[str, str], str] = {}
        def evidence_for(record_id: str, sid: str) -> str:
            nonlocal evidence_count
            key = (record_id, sid)
            if key in evidence_cache:
                return evidence_cache[key]
            source = source_map[sid]
            evidence_id = "ev_kb_" + _digest({"record": record_id, "source": sid})[:18]
            typ = str(source.get("type", "")).casefold()
            evidence_kind = "community_page" if ("community" in typ or "wiki" in typ) else (
                "official_page" if ("official" in typ or "store_listing" in typ) else "other"
            )
            add_evidence_snapshot(conn, {
                "evidence_id": evidence_id, "source_id": sid,
                "source_url": source.get("url"), "page_title": source.get("name"),
                "captured_at": str(source.get("observed_at") or snapshot),
                "language": source.get("language"), "evidence_kind": evidence_kind,
                "locator": {"package_record_id": record_id},
                "review_status": "unreviewed",
                "notes": "Provenance pointer only; this package record is not a verbatim page capture.",
            })
            evidence_cache[key] = evidence_id
            evidence_count += 1
            return evidence_id

        def primary_and_sources(row: dict[str, Any]) -> tuple[str, list[str]]:
            ids = [str(sid) for sid in (row.get("source_ids") or []) if sid in source_map]
            return (ids[0] if ids else package_source), ids

        for fact in facts:
            fid, subject = str(fact["fact_id"]), fact.get("subject_entity_id")
            status = str(fact.get("status", "community")).lower()
            primary, source_ids = primary_and_sources(fact)
            if not subject or subject not in entity_ids or status not in STATUSES:
                conn.execute(
                    """INSERT OR IGNORE INTO knowledge_candidates_v2
                    (candidate_id,candidate_type,source_id,payload_json,status,submitted_at)
                    VALUES(?,'fact',?,?,'pending',?)""",
                    (f"candidate_{fid}", primary, json.dumps(fact, ensure_ascii=False, sort_keys=True), now_iso()),
                )
                continue
            evidence = [{"evidence_id": evidence_for(fid, sid), "stance": "supports"} for sid in source_ids]
            confidence = fact.get("confidence")
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
                confidence = None
            upsert_fact(conn, {
                "fact_id": fid, "subject_id": str(subject),
                "predicate": str(fact.get("predicate") or "describes"),
                "value": fact.get("value"), "status": status, "claim_confidence": confidence,
                "confidence_basis": "Curated snapshot confidence; original source status preserved.",
                "primary_source_id": primary,
                "observed_at": str(fact.get("observed_at") or snapshot),
                "game_version": fact.get("game_version"),
                "notes": str(fact.get("comment") or ""), "evidence": evidence,
            })
            facts_imported += 1

        for relation in relations:
            rid = str(relation["relation_id"])
            left, right = relation.get("from_entity_id"), relation.get("to_entity_id")
            resolved = (
                relation.get("from_resolution", {}).get("status") == "resolved"
                and relation.get("to_resolution", {}).get("status") == "resolved"
                and left in entity_ids and right in entity_ids
            )
            primary, source_ids = primary_and_sources(relation)
            if not resolved:
                conn.execute(
                    """INSERT OR IGNORE INTO knowledge_candidates_v2
                    (candidate_id,candidate_type,source_id,payload_json,status,submitted_at)
                    VALUES(?,'relation',?,?,'pending',?)""",
                    (f"candidate_{rid}", primary, json.dumps(relation, ensure_ascii=False, sort_keys=True), now_iso()),
                )
                continue
            status = str(relation.get("status", "community")).lower()
            if status not in STATUSES:
                status = "community"
            add_relation(
                conn, relation_id=rid, from_entity_id=str(left), to_entity_id=str(right),
                relation_type=str(relation.get("type") or "related_to"),
                status=status,
                confidence=relation.get("confidence") if isinstance(relation.get("confidence"), (int, float)) and not isinstance(relation.get("confidence"), bool) else None,
                source_id=primary,
                evidence_note=str(relation.get("comment") or ""),
                evidence_ids=[evidence_for(rid, sid) for sid in source_ids],
            )
            relations_imported += 1

    report.update({
        "applied": True, "facts_imported": facts_imported,
        "relations_imported": relations_imported, "aliases_seen": alias_count,
        "evidence_snapshots_created": evidence_count,
    })
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import NOCTURNE registries into existing Core v2")
    parser.add_argument("--package", required=True, help="Directory containing manifest.json and four registry JSON files")
    parser.add_argument("--database", required=True, help="Existing Core v2 SQLite database")
    parser.add_argument("--apply", action="store_true", help="Write changes; default is dry-run")
    args = parser.parse_args(argv)
    report = validate_knowledge_package(args.package)
    if not report["ok"]:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2
    if args.apply:
        from .db import connect
        conn = connect(args.database)
        try:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='facts'").fetchone():
                raise KnowledgePackageError("Core v2 schema is not installed; run the existing migration first.")
            report = import_knowledge_package(conn, args.package, dry_run=False)
        finally:
            conn.close()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
