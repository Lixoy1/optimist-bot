"""Strict, deterministic validation for using a versioned fact in a game-domain answer.

This module is deliberately not wired into the live Telegram runtime yet.
It fails closed when domain classification or claim-level evidence is missing.
Warnings preserve source quality distinctions without forcing robotic prose.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any, Iterable, Sequence

STAT_ALIASES = {
    "dominance": "dominance",
    "господство": "dominance",
    "power": "power",
    "боевая мощь": "power",
    "strength": "strength",
    "сила": "strength",
    "arena skills": "arena_skill",
    "arena_skill": "arena_skill",
    "навыки арены": "arena_skill",
    "arena buffs": "arena_buff",
    "arena_buff": "arena_buff",
    "баффы арены": "arena_buff",
}

SUPPORTING_FACT_STANCES = {"supports", "qualifies"}
SUPPORTING_EVIDENCE_SCOPES = {"primary", "supports", "qualifies"}
CONTEXT_ONLY_SCOPES = {"context_only"}


def normalize_stat_id(value: str | None) -> str | None:
    """Normalize known localized stat labels without equating different stats."""
    if value is None:
        return None
    token = re.sub(r"\s+", " ", str(value).casefold().replace("_", " ")).strip()
    if not token:
        return None
    return STAT_ALIASES.get(token, token.replace(" ", "_"))


def _violation(code: str, message: str, *, severity: str = "error", **details: Any) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        **details,
    }


def _today(as_of: str | date | None) -> str:
    if isinstance(as_of, date):
        return as_of.isoformat()
    if isinstance(as_of, str) and as_of.strip():
        return as_of.strip()[:10]
    return datetime.now(timezone.utc).date().isoformat()


def _number_token(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, float):
        token = format(value, ".12g")
    else:
        token = str(value).strip()
    return token.replace(",", ".")


def _contains_number(text: str, value: Any) -> bool:
    token = _number_token(value)
    if not token:
        return False
    normalized = str(text or "").replace(",", ".")
    pattern = r"(?<![\d.])" + re.escape(token) + r"(?![\d.])"
    return re.search(pattern, normalized) is not None


def _number_supported(
    assertion: dict[str, Any],
    evidence_excerpts: Sequence[str],
) -> bool:
    value = assertion.get("value")
    unit = str(assertion.get("unit") or "").strip().casefold()
    if value is None or isinstance(value, bool):
        return False
    for excerpt in evidence_excerpts:
        if not _contains_number(excerpt, value):
            continue
        if unit and unit not in str(excerpt).casefold():
            continue
        return True
    return False


def _fact_stat_id(fact: dict[str, Any]) -> str | None:
    try:
        value = json.loads(str(fact.get("value_json") or "null"))
    except (ValueError, TypeError):
        return None
    if isinstance(value, dict):
        for key in ("stat_id", "stat", "attribute_id"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate
    return None


def validate_fact_claim(
    conn,
    *,
    fact_id: str,
    version: int,
    requested_domains: Iterable[str],
    expected_subject_types: Iterable[str] | None = None,
    claimed_stat_id: str | None = None,
    source_stat_id: str | None = None,
    numeric_assertions: Sequence[dict[str, Any]] | None = None,
    target_game_version: str | None = None,
    target_server_scope: str | None = None,
    as_of: str | date | None = None,
) -> dict[str, Any]:
    """Validate one fact/version before it is used as evidence in an answer.

    A fact must have a reviewed primary/secondary domain link and at least one
    reviewed, supporting evidence snapshot explicitly scoped to that same
    requested domain. A source from a neighboring domain is not enough.

    The caller supplies the requested domain(s), expected entity types, and any
    semantic fields extracted from the drafted claim. This function returns
    structured violations; it never edits the database.
    """
    if isinstance(requested_domains, str):
        requested_domains = [requested_domains]
    domains = tuple(dict.fromkeys(
        str(item).strip()
        for item in requested_domains
        if item is not None and str(item).strip()
    ))
    violations: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    if not domains:
        violations.append(_violation(
            "DOMAIN_REQUIRED",
            "A strict fact claim must be evaluated against at least one explicit game domain.",
        ))

    fact_row = conn.execute(
        """SELECT f.*, e.entity_type AS subject_entity_type,
                  e.canonical_name AS subject_canonical_name
           FROM facts f
           LEFT JOIN entities e ON e.entity_id=f.subject_id
           WHERE f.fact_id=? AND f.version=?""",
        (str(fact_id), int(version)),
    ).fetchone()
    if fact_row is None:
        violations.append(_violation(
            "FACT_NOT_FOUND",
            "The requested fact version does not exist.",
            fact_id=str(fact_id),
            version=int(version),
        ))
        return {
            "allowed": False,
            "fact_id": str(fact_id),
            "version": int(version),
            "requested_domains": list(domains),
            "matched_domains": [],
            "supporting_evidence_ids": [],
            "violations": violations,
            "warnings": warnings,
        }

    fact = dict(fact_row)
    requested_domain_rows = {}
    if domains:
        placeholders = ",".join("?" for _ in domains)
        requested_domain_rows = {
            str(row["domain_id"]): str(row["status"])
            for row in conn.execute(
                f"SELECT domain_id,status FROM game_domains WHERE domain_id IN ({placeholders})",
                domains,
            ).fetchall()
        }
        for domain in domains:
            if domain not in requested_domain_rows:
                violations.append(_violation(
                    "UNKNOWN_DOMAIN",
                    "The requested domain is not registered in the ontology.",
                    domain_id=domain,
                ))
            elif requested_domain_rows[domain] == "deprecated":
                warnings.append(_violation(
                    "DEPRECATED_DOMAIN",
                    "The requested domain is deprecated; use its replacement domain.",
                    severity="warning",
                    domain_id=domain,
                ))

    status = str(fact.get("status") or "")
    if status == "disputed":
        violations.append(_violation(
            "EVIDENCE_CONFLICT",
            "The fact is marked disputed and cannot be used as an unqualified rule.",
        ))
    elif status == "outdated":
        violations.append(_violation(
            "VERSION_STALE",
            "The fact is marked outdated.",
        ))
    elif status == "hypothesis":
        warnings.append(_violation(
            "HYPOTHESIS_ONLY",
            "The fact is a hypothesis, not a confirmed game rule.",
            severity="warning",
        ))
    elif status in {"community", "archive_record", "observed_api"}:
        warnings.append(_violation(
            "SOURCE_STATUS_LIMITED",
            "The fact has a non-official or observational source status and should be attributed accordingly.",
            severity="warning",
            fact_status=status,
        ))

    today = _today(as_of)
    valid_from = fact.get("valid_from")
    if valid_from and str(valid_from)[:10] > today:
        violations.append(_violation(
            "VERSION_NOT_YET_VALID",
            "The fact is not valid yet for the requested evaluation date.",
            valid_from=str(valid_from),
            as_of=today,
        ))

    valid_until = fact.get("valid_until")
    if valid_until and str(valid_until)[:10] < today:
        violations.append(_violation(
            "VERSION_STALE",
            "The fact's validity period has expired.",
            valid_until=str(valid_until),
            as_of=today,
        ))

    fact_server_scope = str(fact.get("server_scope") or "").strip()
    universal_scopes = {"global", "all", "any", "*", "cross-server"}
    if fact_server_scope and fact_server_scope.casefold() not in universal_scopes:
        if not target_server_scope:
            violations.append(_violation(
                "SERVER_SCOPE_REQUIRED",
                "The fact is restricted to a server scope, but no target server was supplied.",
                fact_server_scope=fact_server_scope,
            ))
        elif fact_server_scope.casefold() != str(target_server_scope).strip().casefold():
            violations.append(_violation(
                "SERVER_SCOPE_MISMATCH",
                "The fact's server scope does not match the target player/server.",
                fact_server_scope=fact_server_scope,
                target_server_scope=str(target_server_scope),
            ))

    if target_game_version and fact.get("game_version"):
        if str(target_game_version) != str(fact["game_version"]):
            warnings.append(_violation(
                "VERSION_NOT_CONFIRMED",
                "The fact was captured for a different game version; continued validity has not been proven.",
                severity="warning",
                fact_game_version=str(fact["game_version"]),
                target_game_version=str(target_game_version),
            ))

    if isinstance(expected_subject_types, str):
        expected_subject_types = [expected_subject_types]
    expected_types = {
        str(item) for item in (expected_subject_types or [])
        if item is not None and str(item).strip()
    }
    actual_type = fact.get("subject_entity_type")
    if expected_types and actual_type not in expected_types:
        violations.append(_violation(
            "ENTITY_TYPE_MISMATCH",
            "The fact's subject entity type does not match the type required by the answer claim.",
            expected_subject_types=sorted(expected_types),
            actual_subject_type=actual_type,
            subject_id=str(fact.get("subject_id") or ""),
        ))

    fact_domain_rows = conn.execute(
        """SELECT domain_id,scope_role,review_status,classification_method
           FROM fact_domain_links
           WHERE fact_id=? AND fact_version=?""",
        (str(fact_id), int(version)),
    ).fetchall()
    reviewed_fact_domains = {
        str(row["domain_id"])
        for row in fact_domain_rows
        if row["review_status"] == "reviewed"
        and row["scope_role"] in {"primary", "secondary"}
    }
    matched_domains = sorted(reviewed_fact_domains.intersection(domains))
    if not reviewed_fact_domains:
        violations.append(_violation(
            "UNCLASSIFIED_FACT",
            "The fact has no reviewed primary or secondary domain assignment.",
            fact_domain_links=[
                {
                    "domain_id": str(row["domain_id"]),
                    "scope_role": str(row["scope_role"]),
                    "review_status": str(row["review_status"]),
                    "classification_method": str(row["classification_method"]),
                }
                for row in fact_domain_rows
            ],
        ))
    elif not matched_domains:
        violations.append(_violation(
            "DOMAIN_MISMATCH",
            "The fact is not classified for any of the requested game domains.",
            requested_domains=list(domains),
            reviewed_fact_domains=sorted(reviewed_fact_domains),
        ))

    # Evidence is checked against the exact fact version and the same requested
    # domain. A source link alone or a context-only excerpt cannot support a rule.
    evidence_rows = conn.execute(
        """SELECT fe.evidence_id,fe.stance AS fact_stance,
                  es.review_status AS evidence_review_status,es.excerpt,
                  ed.domain_id,ed.scope_role AS evidence_scope_role,
                  ed.review_status AS evidence_domain_review_status
           FROM fact_evidence fe
           JOIN evidence_snapshots es ON es.evidence_id=fe.evidence_id
           LEFT JOIN evidence_domain_links ed ON ed.evidence_id=es.evidence_id
           WHERE fe.fact_id=? AND fe.fact_version=?""",
        (str(fact_id), int(version)),
    ).fetchall()

    supporting_evidence: dict[str, str] = {}
    contradicting_evidence: set[str] = set()
    target_evidence_seen = False
    for row in evidence_rows:
        # In a multi-domain comparison, evidence must match the specific
        # requested domain(s) to which this exact fact version is reviewed.
        # Merely belonging to any domain in the comparison is insufficient.
        if row["domain_id"] is None or str(row["domain_id"]) not in matched_domains:
            continue
        target_evidence_seen = True
        if row["evidence_review_status"] != "reviewed" or row["evidence_domain_review_status"] != "reviewed":
            continue
        evidence_id = str(row["evidence_id"])
        fact_stance = str(row["fact_stance"])
        evidence_scope = str(row["evidence_scope_role"])
        if fact_stance in SUPPORTING_FACT_STANCES and evidence_scope in SUPPORTING_EVIDENCE_SCOPES:
            supporting_evidence[evidence_id] = str(row["excerpt"] or "")
            if fact_stance == "qualifies" or evidence_scope == "qualifies":
                warnings.append(_violation(
                    "EVIDENCE_QUALIFIES",
                    "The evidence qualifies or narrows the claim; the answer must preserve its conditions.",
                    severity="warning",
                    evidence_id=evidence_id,
                ))
        if fact_stance == "contradicts" or evidence_scope == "contradicts":
            contradicting_evidence.add(evidence_id)

    open_conflicts = conn.execute(
        """SELECT c.conflict_id
           FROM conflicts c
           JOIN conflict_claims cc ON cc.conflict_id=c.conflict_id
           WHERE cc.fact_id=? AND cc.fact_version=? AND c.state='open'""",
        (str(fact_id), int(version)),
    ).fetchall()

    if open_conflicts or contradicting_evidence:
        violations.append(_violation(
            "EVIDENCE_CONFLICT",
            "The fact has unresolved contradictory evidence or an open conflict record in the requested domain.",
            conflict_ids=[str(row["conflict_id"]) for row in open_conflicts],
            contradicting_evidence_ids=sorted(contradicting_evidence),
        ))

    if not supporting_evidence:
        code = "EVIDENCE_DOMAIN_MISMATCH" if evidence_rows and not target_evidence_seen else "MISSING_DOMAIN_EVIDENCE"
        violations.append(_violation(
            code,
            "No reviewed supporting evidence is explicitly scoped to the requested domain.",
            requested_domains=list(domains),
        ))

    if claimed_stat_id:
        # Structured stat metadata stored with the fact is authoritative.
        # A caller-supplied source label is only a fallback for legacy records.
        recorded_stat_id = _fact_stat_id(fact) or source_stat_id
        claimed = normalize_stat_id(claimed_stat_id)
        recorded = normalize_stat_id(recorded_stat_id)
        if claimed and not recorded:
            violations.append(_violation(
                "STAT_UNVERIFIED",
                "The fact has no structured stat identifier to support this stat-specific claim.",
                claimed_stat_id=claimed,
            ))
        elif recorded and claimed and recorded != claimed:
            violations.append(_violation(
                "STAT_SUBSTITUTION",
                "The answer claim uses a different stat identifier from the supporting fact.",
                source_stat_id=recorded,
                claimed_stat_id=claimed,
            ))

    excerpts = list(supporting_evidence.values())
    for assertion in numeric_assertions or []:
        if not isinstance(assertion, dict):
            violations.append(_violation(
                "UNSUPPORTED_NUMBER",
                "Numeric assertions must be structured objects with a value and optional unit.",
            ))
            continue
        if not _number_supported(assertion, excerpts):
            violations.append(_violation(
                "UNSUPPORTED_NUMBER",
                "The numeric value or its unit is not present in the reviewed supporting evidence.",
                value=assertion.get("value"),
                unit=assertion.get("unit"),
            ))

    return {
        "allowed": not any(item["severity"] == "error" for item in violations),
        "fact_id": str(fact_id),
        "version": int(version),
        "requested_domains": list(domains),
        "matched_domains": matched_domains,
        "supporting_evidence_ids": sorted(supporting_evidence),
        "violations": violations,
        "warnings": warnings,
    }


def validate_fact_claims(conn, claims: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Validate an answer's structured fact claims independently, without mixing domains."""
    results = []
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            results.append({
                "claim_index": index,
                "allowed": False,
                "violations": [_violation(
                    "INVALID_CLAIM",
                    "Each answer claim must be a structured object.",
                )],
                "warnings": [],
            })
            continue
        result = validate_fact_claim(
            conn,
            fact_id=str(claim.get("fact_id") or ""),
            version=int(claim.get("version") or 0),
            requested_domains=claim.get("requested_domains") or ([claim["domain_id"]] if claim.get("domain_id") else []),
            expected_subject_types=claim.get("expected_subject_types"),
            claimed_stat_id=claim.get("claimed_stat_id"),
            source_stat_id=claim.get("source_stat_id"),
            numeric_assertions=claim.get("numeric_assertions"),
            target_game_version=claim.get("target_game_version"),
            target_server_scope=claim.get("target_server_scope"),
            as_of=claim.get("as_of"),
        )
        result["claim_index"] = index
        results.append(result)

    return {
        "allowed": all(item.get("allowed", False) for item in results),
        "claim_count": len(results),
        "blocked_claims": [item["claim_index"] for item in results if not item.get("allowed", False)],
        "results": results,
    }


__all__ = [
    "normalize_stat_id",
    "validate_fact_claim",
    "validate_fact_claims",
]
