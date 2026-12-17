from __future__ import annotations

import json
import sqlite3
from typing import Any

from .db import transaction
from .normalization import canonical_json, check_confidence, now_iso, normalize_name, sha256_text

FACT_STATUSES = {
    "archive_record", "observed_api", "official", "confirmed",
    "community", "hypothesis", "disputed", "outdated",
}


def register_source(conn: sqlite3.Connection, source: dict[str, Any]) -> None:
    source_id = str(source["source_id"])
    now = str(source.get("retrieved_at") or now_iso())
    metadata = dict(source)
    snapshot = canonical_json(metadata)
    digest = sha256_text(snapshot)
    with transaction(conn):
        old = conn.execute("SELECT * FROM sources WHERE source_id=?", (source_id,)).fetchone()
        if old is None:
            conn.execute(
                """INSERT INTO sources(source_id,source_type,title,url,language,publisher,url_status,
                   access_status,first_retrieved_at,last_retrieved_at,game_version,notes,metadata_json)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (source_id, source.get("source_type","unknown"), source["title"], source.get("url"),
                 source.get("language"), source.get("publisher"), source.get("url_status","unverified"),
                 source.get("access_status","unknown"), now, now, source.get("game_version"),
                 source.get("notes",""), canonical_json(source.get("metadata",{}))),
            )
        else:
            conn.execute(
                "UPDATE sources SET last_retrieved_at=?,metadata_json=?,notes=? WHERE source_id=?",
                (now, canonical_json(source.get("metadata",{})), source.get("notes",""), source_id),
            )
        last = conn.execute(
            "SELECT version,snapshot_hash FROM source_versions WHERE source_id=? ORDER BY version DESC LIMIT 1",
            (source_id,),
        ).fetchone()
        if not last or last["snapshot_hash"] != digest:
            version = int(last["version"])+1 if last else 1
            conn.execute(
                "INSERT INTO source_versions VALUES(?,?,?,?,?,?)",
                (source_id, version, snapshot, digest, now, "initial" if not last else "metadata_changed"),
            )


def register_entity(
    conn: sqlite3.Connection, entity_id: str, entity_type: str, canonical_name: str,
    *, game_id: str | int | None = None, display_name: str | None = None,
    language: str | None = None, metadata: dict[str, Any] | None = None,
) -> None:
    now = now_iso()
    conn.execute(
        """INSERT INTO entities(entity_id,entity_type,game_id,canonical_name,display_name,
           language,first_seen_at,last_seen_at,metadata_json) VALUES(?,?,?,?,?,?,?,?,?)
           ON CONFLICT(entity_id) DO UPDATE SET last_seen_at=excluded.last_seen_at,
           display_name=COALESCE(excluded.display_name,entities.display_name),
           metadata_json=excluded.metadata_json""",
        (entity_id, entity_type, None if game_id is None else str(game_id), canonical_name,
         display_name, language, now, now, canonical_json(metadata or {})),
    )


def add_alias(
    conn: sqlite3.Connection, entity_id: str, alias_text: str, *,
    language: str | None = None, alias_type: str = "localized",
    resolution_status: str = "confirmed", source_id: str | None = None,
    evidence_id: str | None = None, confidence: float | None = None,
) -> int:
    normalized = normalize_name(alias_text)
    row = conn.execute(
        """SELECT alias_id FROM entity_aliases WHERE entity_id=? AND normalized_alias=?
           AND COALESCE(language,'')=COALESCE(?,'') AND alias_type=? AND resolution_status=?""",
        (entity_id, normalized, language, alias_type, resolution_status),
    ).fetchone()
    if row:
        return int(row["alias_id"])
    cur = conn.execute(
        """INSERT INTO entity_aliases(entity_id,alias_text,normalized_alias,language,alias_type,
           resolution_status,source_id,evidence_id,confidence,created_at)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (entity_id, alias_text, normalized, language, alias_type, resolution_status,
         source_id, evidence_id, check_confidence(confidence), now_iso()),
    )
    return int(cur.lastrowid)


def resolve_alias(conn: sqlite3.Connection, query: str, entity_type: str | None = None) -> dict[str, Any]:
    normalized = normalize_name(query)
    rows = conn.execute(
        """SELECT a.entity_id,a.alias_text,a.resolution_status,e.entity_type,
           e.canonical_name,e.display_name FROM entity_aliases a JOIN entities e
           ON e.entity_id=a.entity_id WHERE a.normalized_alias=?
           AND a.resolution_status IN ('confirmed','unresolved')
           AND (? IS NULL OR e.entity_type=?) ORDER BY a.entity_id""",
        (normalized, entity_type, entity_type),
    ).fetchall()
    unique = {str(r["entity_id"]): dict(r) for r in rows}
    if not unique:
        return {"status": "not_found", "matches": []}
    if len(unique) > 1:
        return {"status": "ambiguous", "matches": list(unique.values())}
    match = next(iter(unique.values()))
    if match["resolution_status"] == "unresolved":
        return {"status": "unresolved_alias", "matches": [match]}
    return {"status": "resolved", **match, "matches": [match]}


def add_entity_snapshot(
    conn: sqlite3.Connection, *, entity_id: str, dataset_version: str,
    source_id: str, record: dict[str, Any], captured_at: str | None = None,
    record_status: str = "archive_record",
) -> tuple[int, str]:
    payload = canonical_json(record)
    digest = sha256_text(payload)
    old = conn.execute(
        "SELECT * FROM entity_snapshots WHERE entity_id=? ORDER BY snapshot_version DESC LIMIT 1",
        (entity_id,),
    ).fetchone()
    if old and old["record_hash"] == digest and old["dataset_version"] == dataset_version:
        return int(old["snapshot_version"]), "unchanged"
    version = int(old["snapshot_version"])+1 if old else 1
    conn.execute(
        """INSERT INTO entity_snapshots(entity_id,snapshot_version,dataset_version,source_id,
           record_json,record_hash,captured_at,record_status) VALUES(?,?,?,?,?,?,?,?)""",
        (entity_id, version, dataset_version, source_id, payload, digest,
         captured_at or now_iso(), record_status),
    )
    return version, "initial" if old is None else "record_changed"


def add_evidence_snapshot(conn: sqlite3.Connection, evidence: dict[str, Any]) -> None:
    values = (
        evidence["source_id"], evidence.get("source_url"), evidence.get("page_title"),
        evidence.get("content_hash"), evidence.get("captured_at") or now_iso(),
        evidence.get("published_at"), evidence.get("game_version"), evidence.get("server_scope"),
        evidence.get("language"), evidence.get("evidence_kind","other"), evidence.get("excerpt"),
        canonical_json(evidence.get("locator",{})), evidence.get("asset_ref"),
        evidence.get("raw_material_ref"), evidence.get("review_status","unreviewed"),
        evidence.get("notes",""),
    )
    old = conn.execute(
        "SELECT * FROM evidence_snapshots WHERE evidence_id=?", (evidence["evidence_id"],)
    ).fetchone()
    if old:
        compare = tuple(old[k] for k in (
            "source_id","source_url","page_title","content_hash","captured_at","published_at",
            "game_version","server_scope","language","evidence_kind","excerpt","locator_json",
            "asset_ref","raw_material_ref","review_status","notes"
        ))
        if compare != values:
            raise ValueError("Evidence IDs are immutable; create a new evidence_id for changed evidence")
        return
    conn.execute(
        """INSERT INTO evidence_snapshots(evidence_id,source_id,source_url,page_title,content_hash,
           captured_at,published_at,game_version,server_scope,language,evidence_kind,excerpt,
           locator_json,asset_ref,raw_material_ref,review_status,notes)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (evidence["evidence_id"], *values),
    )


def upsert_fact(conn: sqlite3.Connection, fact: dict[str, Any]) -> tuple[int, str]:
    status = fact.get("status", "archive_record")
    if status not in FACT_STATUSES:
        raise ValueError(f"Unsupported fact status: {status}")
    value_json = canonical_json(fact.get("value"))
    semantic = {
        "subject_id": fact["subject_id"], "predicate": fact["predicate"],
        "value_json": value_json, "status": status,
        "source_id": fact.get("primary_source_id"),
        "claim_confidence": check_confidence(fact.get("claim_confidence")),
        "notes": str(fact.get("notes","")),
        "derivation_method": fact.get("derivation_method"),
        "derivation_version": fact.get("derivation_version"),
        "derivation_inputs": fact.get("derivation_inputs",[]),
    }
    digest = sha256_text(canonical_json(semantic))
    fact_id = str(fact["fact_id"])
    old = conn.execute(
        "SELECT * FROM facts WHERE fact_id=? ORDER BY version DESC LIMIT 1", (fact_id,)
    ).fetchone()
    if old and old["content_hash"] == digest:
        # A fact can gain new evidence without changing its value or confidence.
        # Preserve the fact version and append only previously unseen evidence links.
        with transaction(conn):
            for link in fact.get("evidence",[]):
                conn.execute(
                    "INSERT OR IGNORE INTO fact_evidence(fact_id,fact_version,evidence_id,stance,note) VALUES(?,?,?,?,?)",
                    (fact_id,int(old["version"]),link["evidence_id"],
                     link.get("stance","supports"),link.get("note","")),
                )
        return int(old["version"]), "unchanged"
    version = int(old["version"])+1 if old else 1
    change = "initial" if old is None else "value_changed"
    with transaction(conn):
        conn.execute(
            """INSERT INTO facts(fact_id,version,subject_id,predicate,value_json,status,
               claim_confidence,confidence_basis,primary_source_id,observed_at,valid_from,valid_until,
               game_version,server_scope,derivation_method,derivation_version,derivation_inputs_json,
               content_hash,change_kind,notes,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (fact_id,version,fact["subject_id"],fact["predicate"],value_json,status,
             semantic["claim_confidence"],fact.get("confidence_basis"),fact.get("primary_source_id"),
             fact.get("observed_at"),fact.get("valid_from"),fact.get("valid_until"),
             fact.get("game_version"),fact.get("server_scope"),fact.get("derivation_method"),
             fact.get("derivation_version"),canonical_json(fact.get("derivation_inputs",[])),
             digest,change,semantic["notes"],now_iso()),
        )
        for link in fact.get("evidence",[]):
            conn.execute(
                "INSERT OR IGNORE INTO fact_evidence(fact_id,fact_version,evidence_id,stance,note) VALUES(?,?,?,?,?)",
                (fact_id,version,link["evidence_id"],link.get("stance","supports"),link.get("note","")),
            )
    return version, change


def add_relation(
    conn: sqlite3.Connection, *, relation_id: str, from_entity_id: str, to_entity_id: str,
    relation_type: str, status: str, confidence: float | None = None,
    source_id: str | None = None, evidence_note: str = "",
    evidence_ids: list[str] | None = None,
) -> tuple[int, str]:
    if status not in FACT_STATUSES:
        raise ValueError(f"Unsupported relation status: {status}")
    payload = (from_entity_id,to_entity_id,relation_type,status,check_confidence(confidence),
               source_id,evidence_note)
    old = conn.execute(
        "SELECT * FROM relations WHERE relation_id=? ORDER BY version DESC LIMIT 1",
        (relation_id,),
    ).fetchone()
    if old and tuple(old[k] for k in (
        "from_entity_id","to_entity_id","relation_type","status","confidence","source_id","evidence_note"
    )) == payload:
        return int(old["version"]), "unchanged"
    version = int(old["version"])+1 if old else 1
    change = "initial" if old is None else "relation_changed"
    with transaction(conn):
        conn.execute(
            """INSERT INTO relations(relation_id,version,from_entity_id,to_entity_id,relation_type,
               status,confidence,source_id,evidence_note,change_kind,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (relation_id,version,*payload,change,now_iso()),
        )
        for evidence_id in evidence_ids or []:
            conn.execute(
                "INSERT OR IGNORE INTO relation_evidence(relation_id,relation_version,evidence_id,stance) VALUES(?,?,?,'supports')",
                (relation_id,version,evidence_id),
            )
    return version, change


def get_fact_evidence(
    conn: sqlite3.Connection, fact_id: str, fact_version: int
) -> list[dict[str, Any]]:
    """Return provenance and review metadata for one immutable fact version."""
    rows = conn.execute(
        """SELECT fe.evidence_id,fe.stance,fe.note,
                  es.review_status,es.evidence_kind,es.source_url,es.page_title,
                  es.published_at,es.captured_at,es.game_version,es.server_scope,
                  s.title AS source_title,s.source_type,s.url_status
           FROM fact_evidence fe
           JOIN evidence_snapshots es ON es.evidence_id=fe.evidence_id
           LEFT JOIN sources s ON s.source_id=es.source_id
           WHERE fe.fact_id=? AND fe.fact_version=?
           ORDER BY es.captured_at DESC,fe.evidence_id""",
        (fact_id, int(fact_version)),
    ).fetchall()
    return [dict(row) for row in rows]


def get_relation_evidence(
    conn: sqlite3.Connection, relation_id: str, relation_version: int
) -> list[dict[str, Any]]:
    """Return provenance and review metadata for one immutable relation version."""
    rows = conn.execute(
        """SELECT re.evidence_id,re.stance,
                  es.review_status,es.evidence_kind,es.source_url,es.page_title,
                  es.published_at,es.captured_at,es.game_version,es.server_scope,
                  s.title AS source_title,s.source_type,s.url_status
           FROM relation_evidence re
           JOIN evidence_snapshots es ON es.evidence_id=re.evidence_id
           LEFT JOIN sources s ON s.source_id=es.source_id
           WHERE re.relation_id=? AND re.relation_version=?
           ORDER BY es.captured_at DESC,re.evidence_id""",
        (relation_id, int(relation_version)),
    ).fetchall()
    return [dict(row) for row in rows]


def get_latest_facts(
    conn: sqlite3.Connection, subject_id: str | None = None, *,
    include_evidence: bool = False,
) -> list[dict[str, Any]]:
    sql = """SELECT f.* FROM facts f WHERE f.version=(
        SELECT MAX(x.version) FROM facts x WHERE x.fact_id=f.fact_id)"""
    args: tuple[Any, ...] = ()
    if subject_id is not None:
        sql += " AND f.subject_id=?"
        args = (subject_id,)
    sql += " ORDER BY f.subject_id,f.predicate,f.fact_id"
    result = [dict(row) for row in conn.execute(sql,args).fetchall()]
    if include_evidence:
        for fact in result:
            fact["evidence"] = get_fact_evidence(
                conn, str(fact["fact_id"]), int(fact["version"])
            )
    return result


def get_latest_relations(
    conn: sqlite3.Connection, entity_id: str | None = None, *,
    include_evidence: bool = False,
) -> list[dict[str, Any]]:
    sql = """SELECT r.* FROM relations r WHERE r.version=(
        SELECT MAX(x.version) FROM relations x WHERE x.relation_id=r.relation_id)"""
    args: tuple[Any, ...] = ()
    if entity_id is not None:
        sql += " AND (r.from_entity_id=? OR r.to_entity_id=?)"
        args = (entity_id, entity_id)
    result = [dict(row) for row in conn.execute(sql,args).fetchall()]
    if include_evidence:
        for relation in result:
            relation["evidence"] = get_relation_evidence(
                conn, str(relation["relation_id"]), int(relation["version"])
            )
    return result


def knowledge_stats(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        "entities": int(conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0]),
        "entity_snapshots": int(conn.execute("SELECT COUNT(*) FROM entity_snapshots").fetchone()[0]),
        "latest_facts": len(get_latest_facts(conn)),
        "fact_versions": int(conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]),
        "sources": int(conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]),
        "evidence": int(conn.execute("SELECT COUNT(*) FROM evidence_snapshots").fetchone()[0]),
        "relations": len(get_latest_relations(conn)),
        "open_conflicts": int(conn.execute("SELECT COUNT(*) FROM conflicts WHERE state='open'").fetchone()[0]),
        "open_gaps": int(conn.execute("SELECT COUNT(*) FROM knowledge_gaps WHERE status IN ('open','investigating','blocked')").fetchone()[0]),
    }
