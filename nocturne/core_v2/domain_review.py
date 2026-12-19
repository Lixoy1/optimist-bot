"""Deterministic, read-only review queue for NOCTURNE domain audit output.

This module does not import, approve, rewrite, or apply domain assignments.
It only prepares a review queue and validates a human-authored decisions file.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from nocturne.core_v2.domain_audit import DOMAIN_IDS

SCHEMA_VERSION = "nocturne-domain-review/1"
DECISIONS_SCHEMA_VERSION = "nocturne-domain-review-decisions/1"
DEPRECATED_DOMAIN_IDS = {"events_rankings"}
REVIEWABLE_DOMAIN_IDS = set(DOMAIN_IDS) - DEPRECATED_DOMAIN_IDS
PRIORITY_LABELS = {0: "P0", 1: "P1", 2: "P2", 3: "P3"}
VALID_DECISIONS = {"approve", "reject", "change", "needs_evidence", "defer"}
VALID_STANCES = {"supports", "qualifies", "context_only"}


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _jsonl_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSONL at {path}:{line_no}: {exc}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"Expected a JSON object at {path}:{line_no}")
        rows.append(value)
    return rows


def _record_id(row: dict[str, Any]) -> str:
    key = "fact_id" if row.get("record_type") == "fact" else "relation_id"
    return str(row.get(key) or "")


def _candidate_domains(row: dict[str, Any]) -> list[dict[str, Any]]:
    candidates = row.get("candidates") or []
    if not isinstance(candidates, list):
        return []
    return [dict(item) for item in candidates if isinstance(item, dict) and item.get("domain_id")]


def _audit_fingerprint(
    snapshot_date: str,
    audit_version: Any,
    audit_counts: dict[str, Any],
    entries: list[dict[str, Any]],
) -> str:
    """Fingerprint every review-relevant field, not just classifier output."""
    payload = {
        "snapshot_date": snapshot_date,
        "audit_version": audit_version,
        "counts": audit_counts,
        "records": sorted(entries, key=lambda row: (row["record_type"], row["record_id"])),
    }
    return hashlib.sha256(_canonical_json(payload)).hexdigest()


def _priority(row: dict[str, Any]) -> tuple[int, list[str]]:
    flags = set(row.get("flags") or [])
    reasons: list[str] = []
    if "MULTIPLE_STAT_TERMS_REVIEW" in flags:
        reasons.append("Несколько названий характеристик в одном факте: проверить точный stat_id и не смешивать Power, Strength и Dominance.")
    if flags.intersection({
        "UNRESOLVED_SUBJECT_ENTITY", "UNRESOLVED_FROM_ENTITY",
        "UNRESOLVED_TO_ENTITY", "MISSING_ENDPOINT_ENTITY",
    }):
        reasons.append("Не разрешена одна из сущностей: сначала установить точный объект факта/отношения.")
    if flags.intersection({"UNKNOWN_SOURCE_ID", "MISSING_SOURCE_REFERENCE"}):
        reasons.append("Ссылка на источник отсутствует или не разрешается в пакете знаний.")
    if reasons:
        return 0, reasons

    if "POSSIBLE_CROSS_DOMAIN" in flags:
        reasons.append("Есть сильные сигналы нескольких игровых доменов: определить основной домен и допустимые вторичные связи.")
    if "AMBIGUOUS_DOMAIN" in flags:
        reasons.append("Классификатор не выбрал единственный домен: нужен разбор смысла факта и источника.")
    if reasons:
        return 1, reasons

    if row.get("assignment_status") == "proposed":
        return 2, ["Есть предложенный домен, но это только эвристика, а не утверждённая классификация."]
    if row.get("assignment_status") == "weak_signal":
        return 3, ["Сигнал слабый: не назначать домен без прямой опоры на содержание и источник."]
    if row.get("assignment_status") == "unclassified":
        return 3, ["Сигнала домена нет: проверить, нужен ли новый домен, общий домен или отсутствие разметки."]
    return 3, ["Нужна ручная проверка."]


def _queue_entry(row: dict[str, Any], snapshot_date: str) -> dict[str, Any]:
    priority, reasons = _priority(row)
    record_type = str(row.get("record_type") or "")
    record_id = _record_id(row)
    sources = [str(x) for x in (row.get("source_ids") or []) if str(x).strip()]
    candidates = _candidate_domains(row)
    locator_available = row.get("evidence_locator_available") is True
    entry: dict[str, Any] = {
        "record_type": record_type,
        "record_id": record_id,
        "audit_snapshot_date": snapshot_date,
        "priority": PRIORITY_LABELS[priority],
        "priority_rank": priority,
        "priority_reasons": reasons,
        "assignment_status": row.get("assignment_status"),
        "proposed_primary_domain": row.get("primary_candidate"),
        "proposed_secondary_domains": list(row.get("secondary_candidates") or []),
        "candidate_domains": candidates,
        "flags": list(row.get("flags") or []),
        "source_ids": sources,
        "evidence_locator_available": locator_available,
        "evidence_state": "locator_present" if locator_available else (
            "source_reference_only" if sources else "no_source_reference"
        ),
        "review_status": row.get("review_status", "unreviewed"),
        "classification_method": row.get("classification_method", "heuristic"),
        "source_status": row.get("status"),
    }
    if record_type == "fact":
        entry.update({
            "subject": row.get("subject"),
            "subject_entity_id": row.get("subject_entity_id"),
            "subject_entity_type": row.get("subject_entity_type"),
            "predicate": row.get("predicate"),
            "category": row.get("category"),
            "value": row.get("value"),
            "comment": row.get("comment"),
            "stat_terms": list(row.get("stat_terms") or []),
            "game_version": row.get("game_version"),
            "observed_at": row.get("observed_at"),
        })
    elif record_type == "relation":
        entry.update({
            "from_entity_id": row.get("from_entity_id"),
            "from_entity_type": row.get("from_entity_type"),
            "to_entity_id": row.get("to_entity_id"),
            "to_entity_type": row.get("to_entity_type"),
            "relation_type": row.get("relation_type"),
            "comment": row.get("comment"),
        })
    else:
        raise ValueError(f"Unsupported record_type {record_type!r} for {record_id!r}")
    if not record_id:
        raise ValueError(f"Audit row is missing its record ID: {row!r}")
    return entry


def build_review_queue(
    audit_summary: dict[str, Any],
    fact_rows: list[dict[str, Any]],
    relation_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Convert audit output into a stable, sortable queue plus its fingerprint."""
    snapshot_date = str(audit_summary.get("snapshot_date") or "")
    if not snapshot_date:
        raise ValueError("Audit summary is missing snapshot_date")
    raw_rows = fact_rows + relation_rows
    ids = [(_record_id(row), str(row.get("record_type") or "")) for row in raw_rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Audit contains duplicate record IDs")

    entries = [_queue_entry(row, snapshot_date) for row in raw_rows]
    entries.sort(key=lambda row: (
        row["priority_rank"],
        -max((int(c.get("score") or 0) for c in row["candidate_domains"]), default=0),
        row["record_type"],
        row["record_id"],
    ))
    audit_counts = audit_summary.get("counts") or {}
    audit_version = audit_summary.get("audit_version")
    fingerprint = _audit_fingerprint(snapshot_date, audit_version, audit_counts, entries)
    priority_counts = Counter(row["priority"] for row in entries)
    type_counts = Counter(row["record_type"] for row in entries)
    flag_counts = Counter(flag for row in entries for flag in row["flags"])
    evidence_counts = Counter(row["evidence_state"] for row in entries)
    summary = {
        "schema_version": SCHEMA_VERSION,
        "audit_snapshot_date": snapshot_date,
        "audit_snapshot_fingerprint": fingerprint,
        "source_audit_version": audit_version,
        "source_audit_counts": audit_counts,
        "read_only": True,
        "applies_decisions": False,
        "counts": {
            "total": len(entries),
            "by_type": dict(sorted(type_counts.items())),
            "by_priority": {label: priority_counts.get(label, 0) for label in PRIORITY_LABELS.values()},
            "by_evidence_state": dict(sorted(evidence_counts.items())),
            "by_flag": dict(sorted(flag_counts.items())),
        },
        "priority_policy": {
            "P0": "Identity/stat/source integrity risks; review before domain approval.",
            "P1": "Ambiguous or cross-domain facts; prevent mode and stat mixing.",
            "P2": "Clear heuristic proposal awaiting source-level human review.",
            "P3": "Weak or absent domain signal; do not force a classification.",
        },
        "safety_policy": "No decision in this queue changes package JSON, SQLite, runtime retrieval, or bot personality.",
    }
    return {"summary": summary, "items": entries}


def write_review_queue(queue: dict[str, Any], output_dir: str | Path) -> dict[str, str]:
    root = Path(output_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    paths = {
        "summary": root / "review_queue_summary.json",
        "jsonl": root / "review_queue.jsonl",
        "csv": root / "review_queue.csv",
        "template": root / "review_decisions.template.json",
    }
    paths["summary"].write_text(json.dumps(queue["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths["jsonl"].write_text(
        "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in queue["items"]),
        encoding="utf-8",
    )
    fields = sorted({key for item in queue["items"] for key in item})
    with paths["csv"].open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for item in queue["items"]:
            writer.writerow({
                key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
                for key, value in item.items()
            })
    template = {
        "schema_version": DECISIONS_SCHEMA_VERSION,
        "audit_snapshot_date": queue["summary"]["audit_snapshot_date"],
        "audit_snapshot_fingerprint": queue["summary"]["audit_snapshot_fingerprint"],
        "reviewer": "",
        "reviewed_at": "",
        "decisions": [],
        "decision_contract": {
            "approve": "Accept the proposed primary domain; requires exact domain-scoped source locator and excerpt.",
            "change": "Choose a valid domain; if it was not a candidate, explain the semantic reason; requires evidence.",
            "reject": "Reject the current proposal; provide a reason.",
            "needs_evidence": "Keep unreviewed until a precise source location/excerpt is available.",
            "defer": "Leave unchanged for later review.",
        },
        "evidence_item_shape": {
            "source_id": "must match a source_id on the queue item",
            "domain_id": "the exact domain this excerpt supports or qualifies",
            "locator": "URL + section, page, heading, timestamp, or another precise location",
            "stance": "supports | qualifies | context_only",
            "excerpt": "short source excerpt or a precise quotation/paraphrase note",
        },
    }
    paths["template"].write_text(json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {key: str(path) for key, path in paths.items()}


def _aware_iso_datetime(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def validate_review_decisions(
    queue_summary: dict[str, Any],
    queue_items: list[dict[str, Any]],
    decisions_doc: dict[str, Any],
) -> dict[str, Any]:
    """Validate decision structure and provenance; never applies any decision."""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def error(code: str, message: str, **details: Any) -> None:
        errors.append({"code": code, "message": message, **details})

    def warning(code: str, message: str, **details: Any) -> None:
        warnings.append({"code": code, "message": message, **details})

    if decisions_doc.get("schema_version") != DECISIONS_SCHEMA_VERSION:
        error("SCHEMA_VERSION_MISMATCH", "Unsupported review decisions schema version.")
    if decisions_doc.get("audit_snapshot_date") != queue_summary.get("audit_snapshot_date"):
        error("AUDIT_DATE_MISMATCH", "Decisions belong to a different audit snapshot.")
    actual_fingerprint = _audit_fingerprint(
        str(queue_summary.get("audit_snapshot_date") or ""),
        queue_summary.get("source_audit_version"),
        queue_summary.get("source_audit_counts") or {},
        queue_items,
    )
    if actual_fingerprint != queue_summary.get("audit_snapshot_fingerprint"):
        error("QUEUE_CONTENT_FINGERPRINT_MISMATCH", "The review queue content was edited after its fingerprint was generated.")
    if decisions_doc.get("audit_snapshot_fingerprint") != queue_summary.get("audit_snapshot_fingerprint"):
        error("AUDIT_FINGERPRINT_MISMATCH", "Decisions belong to a different audit snapshot.")

    decisions = decisions_doc.get("decisions")
    if not isinstance(decisions, list):
        error("DECISIONS_NOT_ARRAY", "The decisions field must be an array.")
        decisions = []
    if decisions and not str(decisions_doc.get("reviewer") or "").strip():
        error("REVIEWER_REQUIRED", "A reviewer name/ID is required for a non-empty decision set.")
    if decisions and not _aware_iso_datetime(decisions_doc.get("reviewed_at")):
        error("REVIEW_TIMESTAMP_REQUIRED", "reviewed_at must be an ISO-8601 timestamp with timezone.")

    index = {
        (str(item.get("record_type")), str(item.get("record_id"))): item
        for item in queue_items
    }
    seen: set[tuple[str, str]] = set()
    checked = 0
    for pos, decision in enumerate(decisions):
        if not isinstance(decision, dict):
            error("INVALID_DECISION_ROW", "Each decision must be an object.", index=pos)
            continue
        checked += 1
        record_type = str(decision.get("record_type") or "")
        record_id = str(decision.get("record_id") or "")
        key = (record_type, record_id)
        if record_type not in {"fact", "relation"} or not record_id:
            error("INVALID_RECORD_REFERENCE", "record_type and record_id must identify a fact or relation.", index=pos)
            continue
        if key in seen:
            error("DUPLICATE_DECISION", "A record may appear only once in a decision file.", index=pos, record_type=record_type, record_id=record_id)
            continue
        seen.add(key)
        item = index.get(key)
        if item is None:
            error("UNKNOWN_RECORD", "Decision references a record that is not in this review queue.", index=pos, record_type=record_type, record_id=record_id)
            continue

        action = str(decision.get("decision") or "")
        if action not in VALID_DECISIONS:
            error("INVALID_ACTION", "Unsupported decision action.", index=pos, decision=action)
            continue
        note = str(decision.get("note") or decision.get("reason") or "").strip()
        proposed = item.get("proposed_primary_domain")
        raw_target = decision.get("primary_domain")
        target_domain = raw_target if isinstance(raw_target, str) else ""
        if raw_target is not None and not isinstance(raw_target, str):
            error("INVALID_PRIMARY_DOMAIN_VALUE", "primary_domain must be a string.", index=pos, record_id=record_id)

        if action == "approve":
            if not proposed:
                error("NO_PROPOSAL_TO_APPROVE", "This item has no proposed primary domain; use change or defer.", index=pos, record_id=record_id)
            if target_domain != proposed:
                error("APPROVAL_DOMAIN_MISMATCH", "approve must explicitly repeat the proposed primary domain.", index=pos, expected=proposed, actual=raw_target)
        elif action == "change":
            if not target_domain:
                error("CHANGED_DOMAIN_REQUIRED", "change requires primary_domain.", index=pos, record_id=record_id)
            elif target_domain not in REVIEWABLE_DOMAIN_IDS:
                error("UNKNOWN_OR_DEPRECATED_DOMAIN", "The selected domain is unknown or deprecated.", index=pos, primary_domain=target_domain)
            elif target_domain not in {x.get("domain_id") for x in item.get("candidate_domains", [])} and not note:
                error("CHANGE_RATIONALE_REQUIRED", "Changing to a domain outside the heuristic candidates requires a written rationale.", index=pos, record_id=record_id, primary_domain=target_domain)
        elif action == "reject" and not note:
            error("REJECTION_REASON_REQUIRED", "Rejecting a proposed classification requires a reason.", index=pos, record_id=record_id)
        elif action == "needs_evidence" and not note:
            error("EVIDENCE_GAP_NOTE_REQUIRED", "Explain what source evidence is missing.", index=pos, record_id=record_id)

        if action in {"approve", "change"}:
            if not target_domain:
                error("PRIMARY_DOMAIN_REQUIRED", "approve/change requires primary_domain.", index=pos, record_id=record_id)
            elif target_domain not in REVIEWABLE_DOMAIN_IDS:
                error("UNKNOWN_OR_DEPRECATED_DOMAIN", "The selected domain is unknown or deprecated.", index=pos, primary_domain=target_domain)
            raw_secondary = decision.get("secondary_domains") or []
            if not isinstance(raw_secondary, list):
                error("INVALID_SECONDARY_DOMAINS", "secondary_domains must be an array.", index=pos, record_id=record_id)
                raw_secondary = []
            secondary = [value for value in raw_secondary if isinstance(value, str) and value.strip()]
            if len(secondary) != len(raw_secondary):
                error("INVALID_SECONDARY_DOMAIN_VALUE", "Each secondary domain must be a non-empty string.", index=pos, record_id=record_id)
            if len(secondary) != len(set(secondary)):
                error("DUPLICATE_SECONDARY_DOMAIN", "secondary_domains must not contain duplicates.", index=pos, record_id=record_id)
            if target_domain in secondary:
                error("PRIMARY_REPEATED_AS_SECONDARY", "The primary domain must not be repeated as a secondary domain.", index=pos, record_id=record_id)
            assigned_domains = [target_domain] + secondary
            for domain_id in secondary:
                if domain_id not in REVIEWABLE_DOMAIN_IDS:
                    error("UNKNOWN_OR_DEPRECATED_DOMAIN", "A secondary domain is unknown or deprecated.", index=pos, domain_id=domain_id)

            evidence = decision.get("evidence")
            if not isinstance(evidence, list) or not evidence:
                error("EVIDENCE_REQUIRED", "approve/change requires exact evidence locator(s) and excerpt(s).", index=pos, record_id=record_id)
                continue
            item_sources = set(item.get("source_ids") or [])
            supported_domains: set[str] = set()
            for epos, evidence_item in enumerate(evidence):
                if not isinstance(evidence_item, dict):
                    error("INVALID_EVIDENCE", "Evidence items must be objects.", index=pos, evidence_index=epos)
                    continue
                source_id = str(evidence_item.get("source_id") or "")
                domain_id = str(evidence_item.get("domain_id") or "")
                locator = str(evidence_item.get("locator") or "").strip()
                excerpt = str(evidence_item.get("excerpt") or "").strip()
                stance = str(evidence_item.get("stance") or "")
                if source_id not in item_sources:
                    error("EVIDENCE_SOURCE_NOT_LINKED", "Evidence source_id must already be linked to this record.", index=pos, evidence_index=epos, source_id=source_id)
                if domain_id not in assigned_domains:
                    error("EVIDENCE_DOMAIN_MISMATCH", "Evidence must be scoped to the exact primary or secondary domain it supports.", index=pos, evidence_index=epos, domain_id=domain_id)
                if len(locator) < 5:
                    error("PRECISE_LOCATOR_REQUIRED", "Evidence locator must identify a page, section, URL fragment, timestamp, or equivalent location.", index=pos, evidence_index=epos)
                if not excerpt:
                    error("EVIDENCE_EXCERPT_REQUIRED", "Evidence excerpt/quotation note cannot be empty.", index=pos, evidence_index=epos)
                if stance not in VALID_STANCES:
                    error("INVALID_EVIDENCE_STANCE", "Evidence stance must be supports, qualifies, or context_only.", index=pos, evidence_index=epos, stance=stance)
                if stance in {"supports", "qualifies"} and source_id in item_sources and domain_id in assigned_domains and len(locator) >= 5 and excerpt:
                    supported_domains.add(domain_id)
            for domain_id in assigned_domains:
                if domain_id and domain_id not in supported_domains:
                    error("DOMAIN_SUPPORTING_EVIDENCE_REQUIRED", "Each assigned domain requires its own linked supporting or qualifying evidence.", index=pos, record_id=record_id, domain_id=domain_id)

        if action in {"needs_evidence", "defer"}:
            warning("RECORD_REMAINS_UNREVIEWED", "This decision does not approve or change a domain assignment.", record_id=record_id, decision=action)

    return {
        "schema_version": "nocturne-domain-review-validation/1",
        "valid": not errors,
        "applied": False,
        "checked_decisions": checked,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "policy": "Validation only. No package, database, runtime, or personality changes are made.",
    }


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or validate a read-only NOCTURNE domain review queue.")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="Build a priority review queue from domain audit outputs.")
    build.add_argument("--audit-dir", required=True)
    build.add_argument("--output-dir", required=True)
    validate = sub.add_parser("validate", help="Validate a human review decisions JSON file; never applies it.")
    validate.add_argument("--queue-dir", required=True)
    validate.add_argument("--decisions", required=True)
    validate.add_argument("--report", help="Optional path for validation JSON report.")
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        if args.command == "build":
            audit_dir = Path(args.audit_dir).expanduser().resolve()
            summary = _read_json(audit_dir / "audit_summary.json")
            facts = _jsonl_rows(audit_dir / "fact_domain_audit.jsonl")
            relations = _jsonl_rows(audit_dir / "relation_domain_audit.jsonl")
            queue = build_review_queue(summary, facts, relations)
            outputs = write_review_queue(queue, args.output_dir)
            print(json.dumps({"summary": queue["summary"], "outputs": outputs}, ensure_ascii=False, indent=2))
            return 0

        queue_dir = Path(args.queue_dir).expanduser().resolve()
        queue_summary = _read_json(queue_dir / "review_queue_summary.json")
        queue_items = _jsonl_rows(queue_dir / "review_queue.jsonl")
        decisions_doc = _read_json(Path(args.decisions).expanduser().resolve())
        result = validate_review_decisions(queue_summary, queue_items, decisions_doc)
        rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.report:
            Path(args.report).expanduser().resolve().write_text(rendered, encoding="utf-8")
        print(rendered, end="")
        return 0 if result["valid"] else 1
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"domain review failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
