"""Read-only domain classification audit for a NOCTURNE knowledge package.

This module proposes domain assignments for review. It never writes to the
package, SQLite, the live expert runtime, or personality configuration.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

PACKAGE_FILES = ("manifest.json", "sources.json", "entities.json", "facts.json", "relations.json")

# Keep this seed list aligned with migrations 003-007. Suggestions are never inserted
# into game_domain_links automatically; the audit is a review queue only.
DOMAIN_IDS = {
    "game_systems", "warden_system", "guild_system", "competitive_modes",
    "family_system", "warden_roster", "warden_talents", "warden_attributes",
    "account_progression", "account_dominance", "warden_dominance",
    "intimacy_dominance", "warden_power",
    "guild_management", "rite_of_war", "guild_economy", "arena", "league",
    "fishing", "bloodtide", "underworld", "exploration", "masquerade",
    "conclave", "courtyard", "familiars", "events_rankings",
    "resources_economy", "heirs", "marriage", "lover_relationships",
    "lover_lodge", "treasury_museum", "sinistria", "wild_hunt",
    "catacombs", "ghost_hunting", "dark_lake_temple", "dark_lake_bulk_redeem",
    "events", "rankings",
}

# Strong, mode-specific terms score more than broad category labels. A match is
# a proposal, not proof: reviewers must inspect the claim and its source excerpt.
DOMAIN_RULES: tuple[tuple[str, re.Pattern[str], int, str], ...] = (
    ("rite_of_war", re.compile(
        r"\brite\s+of\s+war\b|\bguild\s+war\b|\bguild\s+vs\s+guild\b|"
        r"войн\w*\s+гильд|гильд\w*\s+войн\w*|\bгвг\b|"
        r"watchtowers?|watch\s*towers?|outposts?|dominator|sentinel|striker|reaper",
        re.I), 10, "explicit Rite of War / guild-war terminology"),
    ("dark_lake_bulk_redeem", re.compile(
        r"dark\s+lake\s+temple.{0,60}bulk\s+redeem|bulk\s+redeem|"
        r"массов\w*.{0,30}(?:получен|обмен)\w*",
        re.I), 10, "explicit Dark Lake Temple bulk-redeem feature"),
    ("dark_lake_temple", re.compile(
        r"dark\s+lake\s+temple|храм\s+т[её]мн\w*\s+озер\w*",
        re.I), 7, "Dark Lake Temple umbrella system"),
    ("fishing", re.compile(
        r"\bfishing\b|рыбалк\w*|dark\s+lake\s+fishing|"
        r"waterlogged\s+treasure|dark\s+chasm\s+titan|покл[её]вк|\bулов\w*",
        re.I), 10, "explicit Fishing activity terminology"),
    ("bloodtide", re.compile(
        r"\bbloodtide\b|кровав\w*\s+прилив\w*|valiant\s+slate",
        re.I), 10, "explicit Bloodtide terminology"),
    ("league", re.compile(
        r"warden\s+league|лига\s+смотрител\w*|\bthe\s+league\b",
        re.I), 10, "explicit Warden League terminology"),
    ("arena", re.compile(
        r"\barena\b|арен\w*|arena\s+skills|arena\s+buffs|"
        r"random\s+challenge|direct\s+challenge|revenge\s+challenge",
        re.I), 10, "explicit Arena terminology"),
    ("underworld", re.compile(
        r"\bunderworld\b|нижн\w*\s+мир|abyssus|soul\s+crystals|"
        r"wells\s+of\s+tears|corpseshrooms",
        re.I), 10, "explicit Underworld terminology"),
    ("exploration", re.compile(
        r"\bexploration\b|исследован\w*|exploration\s+chapter|"
        r"chapter\s+boss|bat\s+cost|глав\w*\s+исследован",
        re.I), 9, "explicit Exploration terminology"),
    ("masquerade", re.compile(
        r"\bmasquerade\b|маскарад|tour\s+map|luck\s+regeneration|"
        r"repair\s+rewards",
        re.I), 10, "explicit Masquerade terminology"),
    ("conclave", re.compile(
        r"\bconclave\b|конклав|assembly\s+points|seal\s+trees|"
        r"council\s+points",
        re.I), 10, "explicit Conclave terminology"),
    ("courtyard", re.compile(
        r"\bcourtyard\b|двор\w*|сад\w*|courtyard\s+boons|"
        r"visitor\s+gifts",
        re.I), 9, "explicit Courtyard terminology"),
    ("familiars", re.compile(
        r"\bfamiliars?\b|фамильяр\w*|familiar\s+nest|"
        r"conjunction|mutation\s+potions?|bond\s+inheritance|"
        r"familiar\s+species",
        re.I), 10, "explicit Familiar terminology"),
    ("heirs", re.compile(
        r"\bheirs?\b|наследник\w*|nursery|ясл\w*|"
        r"school\s+training|школ\w*\s+наслед|child\s+talent",
        re.I), 10, "explicit Heir / Nursery / School terminology"),
    ("marriage", re.compile(
        r"\bmarriage\b|\bmarry\b|\bwedding\b|\bproposal\s+ring\b|"
        r"межсерверн\w*\s+брак|свадебн\w*\s+кольц|брачн\w*",
        re.I), 10, "explicit Marriage terminology"),
    ("lover_lodge", re.compile(
        r"lover['’ ]s\s+lodge|домик\s+возлюблен|lover\s+lodge",
        re.I), 10, "explicit Lover's Lodge terminology"),
    ("lover_relationships", re.compile(
        r"\blovers?\b|партн[её]р\w*|intimacy|близост\w*|"
        r"attraction|влечени\w*|affinity|довер\w*|scarlet\s+bonds|"
        r"кровн\w*\s+уз",
        re.I), 8, "relationship / Lover terminology"),
    ("treasury_museum", re.compile(
        r"treasury|museum|казначейств\w*|музе\w*|blood\s+seal|"
        r"exhibits?|showcases?|экспонат\w*",
        re.I), 10, "explicit Treasury / Museum terminology"),
    ("sinistria", re.compile(
        r"\bsinistria\b|синистри\w*|citadel\s+treasures|old\s+storage",
        re.I), 10, "explicit Sinistria terminology"),
    ("wild_hunt", re.compile(
        r"wild\s+hunt|дика\w*\s+охот|hunt\s+flag|охотнич\w*\s+флаг",
        re.I), 10, "explicit Wild Hunt terminology"),
    ("catacombs", re.compile(
        r"\bcatacombs?\b|катакомб\w*",
        re.I), 10, "explicit Catacombs terminology"),
    ("ghost_hunting", re.compile(
        r"ghost\s+hunting|охот\w*\s+на\s+призрак|ghost\s+library",
        re.I), 10, "explicit Ghost Hunting terminology"),
    ("guild_economy", re.compile(
        r"guild\s+(?:donation|currency|store|wealth)|гильдейск\w*\s+"
        r"(?:валют|монет|взнос|пожертв)|daily\s+guild\s+donation",
        re.I), 8, "guild-specific economy terminology"),
    ("guild_management", re.compile(
        r"guildmaster|гильдмастер|guild\s+officer|офицер\w*\s+гильд|"
        r"guild\s+member|участник\w*\s+гильд",
        re.I), 7, "guild administration / membership terminology"),
    ("warden_talents", re.compile(
        r"warden\s+talent|талант\w*\s+смотрител|talent\s+catalog|"
        r"зв[её]зд\w*\s+талант|talent\s+exp|talent\s+star",
        re.I), 8, "Warden talent and star terminology"),
    ("warden_dominance", re.compile(
        r"\b(?:individual\s+)?warden\s+dominance\b|"
        r"\bdominance\s+of\s+(?:a\s+)?warden\b|"
        r"господств\w*\s+смотрител\w*",
        re.I), 10, "Warden Dominance component; distinct from Intimacy Dominance and Power"),
    ("intimacy_dominance", re.compile(
        r"\bintimacy\s+dominance\b|"
        r"\bdominance\s+from\s+intimacy\b|"
        r"господств\w*\s+близост\w*",
        re.I), 10, "Intimacy Dominance component; distinct from Warden Dominance"),
    ("account_dominance", re.compile(
        r"\b(?:account|profile|total|lord)\s+dominance\b|"
        r"\bdominance\s+(?:total|of\s+(?:the\s+)?(?:account|profile|lord))\b|"
        r"(?:общее|профильн\w*|суммарн\w*)\s+господств\w*|"
        r"господств\w*\s+(?:профиля|аккаунта|лорда)",
        re.I), 10, "Aggregate/profile Dominance; keep its components separate"),
    ("account_dominance", re.compile(
        r"\bdominance\b|господств\w*|доминир\w*",
        re.I), 4, "Generic Dominance wording is ambiguous until its component or aggregate scope is identified"),
    ("warden_power", re.compile(
        r"\bwarden\s+power\b|"
        r"\bpower\s+(?:metric|potential|score|rating|formula)\b|"
        r"\bcombat\s+power\b|боева\w*\s+мощ\w*|"
        r"мощ\w*\s+смотрител\w*",
        re.I), 10, "Explicit Warden Power metric; do not infer it from Dominance or Strength alone"),
    ("warden_power", re.compile(
        r"\bpower\b|\bмощь\b",
        re.I), 4, "Generic Power wording is a weak signal until the metric is identified"),
    ("warden_attributes", re.compile(
        r"warden\s+stat|warden\s+attribute|атрибут\w*\s+смотрител|"
        r"\bstrength\b|\ballure\b|\bintellect\b|\bspirit\b|"
        r"\battributes?\b|"
        r"\bсила\b|\bхаризма\b|\bинтеллект\b|\bволя\b",
        re.I), 8, "Four Warden attributes; keep Power and Dominance as separate metrics"),
    ("warden_roster", re.compile(
        r"warden\s+roster|warden\s+team|состав\w*\s+смотрител|"
        r"команд\w*\s+смотрител|starting\s+five|defense\s+roster",
        re.I), 7, "Warden roster / team terminology"),
    ("events", re.compile(
        r"soulfire\s+cemetery|hunter['’ ]s\s+rest|nightwings?\s+race|"
        r"shrouded\s+seas|fortune\s+roulette|dracula['’ ]s\s+vault|"
        r"banquets?|timed\s+event|event\s+forecast|"
        r"прогноз\w*\s+событ|расписан\w*\s+событ",
        re.I), 9, "explicit event or event-calendar terminology"),
    ("rankings", re.compile(
        r"leaderboards?|rankings?|ranked\s+event|"
        r"рейтин\w*|таблиц\w*\s+лидер|ранг\w*",
        re.I), 9, "explicit ranking / leaderboard terminology"),
    ("resources_economy", re.compile(
        r"resource\s+economy|экономик\w*\s+ресурс|"
        r"кров\w*|нектар\w*|летуч\w*\s+мыш|diamonds?|алмаз\w*|"
        r"resource\s+spend|resource\s+cost",
        re.I), 4, "general resource-economy terminology"),
)

CATEGORY_RULES = {
    "familiars": ("familiars", 6),
    "family": ("family_system", 5),
    "relationships": ("lover_relationships", 4),
    "characters_and_family": ("family_system", 4),
    "warden_profile": ("warden_roster", 4),
    "attributes": ("warden_attributes", 4),
    "power": ("warden_power", 2),
    "dominance": ("account_dominance", 2),
    "warden_dominance": ("warden_dominance", 8),
    "intimacy_dominance": ("intimacy_dominance", 8),
    "account_dominance": ("account_dominance", 8),
    "rankings": ("rankings", 8),
    "schedule": ("events", 5),
    "events": ("events", 8),
    "event_mechanics": ("events", 7),
    "economy": ("resources_economy", 3),
    "resource_economy": ("resources_economy", 4),
    "game_system": ("game_systems", 1),
    "game_modes": ("game_systems", 1),
}

STAT_PATTERN = re.compile(r"\bdominance\b|\bpower\b|\bstrength\b|доминир\w*|господств\w*|сил\w*", re.I)


def _load_object(root: Path, filename: str) -> dict[str, Any]:
    path = root / filename
    if not path.is_file():
        raise ValueError(f"Missing package file: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{filename} must contain a JSON object")
    return payload


def _load_items(root: Path, filename: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    payload = _load_object(root, filename)
    if not isinstance(payload.get("items"), list):
        raise ValueError(f"{filename} must contain an items array")
    items = payload["items"]
    if any(not isinstance(item, dict) for item in items):
        raise ValueError(f"{filename} items must all be objects")
    return payload, items


def _flatten(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, dict):
        return " ".join(f"{key} {_flatten(item)}" for key, item in value.items())
    if isinstance(value, list):
        return " ".join(_flatten(item) for item in value)
    return str(value)


def _normal(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").casefold().replace("ё", "е").replace("_", " ")).strip()


def _candidate_scores(
    text: str,
    *,
    category: str = "",
    entity: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    scores: dict[str, dict[str, Any]] = {}

    def add(domain_id: str, score: int, reason: str) -> None:
        if domain_id not in DOMAIN_IDS:
            return
        entry = scores.setdefault(domain_id, {"score": 0, "reasons": []})
        entry["score"] += score
        if reason not in entry["reasons"]:
            entry["reasons"].append(reason)

    normalized = _normal(text)
    for domain_id, pattern, score, reason in DOMAIN_RULES:
        if pattern.search(normalized):
            add(domain_id, score, reason)

    category_key = _normal(category)
    if category_key in CATEGORY_RULES:
        domain_id, score = CATEGORY_RULES[category_key]
        add(domain_id, score, f"fact category: {category_key}")

    if entity:
        entity_id = str(entity.get("entity_id") or "")
        entity_type = str(entity.get("entity_type") or "")
        entity_name = _normal(str(entity.get("name") or entity.get("name_ru") or ""))
        entity_text = " ".join(
            str(entity.get(key) or "")
            for key in ("entity_id", "name", "name_ru", "canonical_name", "display_name", "entity_type")
        ) + " " + _flatten(entity.get("aliases"))

        # Generic metric entities such as "Dominance" are deliberately not
        # treated as proof of a component. Only canonical, scoped metric IDs
        # may provide a strong identity signal.
        generic_metric_alias = (
            entity_type in {"metric", "progress_marker"}
            and entity_name in {"dominance", "power"}
        )
        if not generic_metric_alias:
            for domain_id, pattern, score, reason in DOMAIN_RULES:
                if pattern.search(_normal(entity_text)):
                    add(domain_id, min(score, 7), f"subject entity resolves to {entity_id}")

        if entity_type == "metric":
            canonical_metric_domains = {
                "metric_power": ("warden_power", "canonical subject entity is Warden Power"),
                "metric_warden_dominance": ("warden_dominance", "canonical subject entity is Warden Dominance"),
                "metric_intimacy_dominance": ("intimacy_dominance", "canonical subject entity is Intimacy Dominance"),
            }
            metric_mapping = canonical_metric_domains.get(entity_id)
            if metric_mapping:
                add(metric_mapping[0], 9, metric_mapping[1])
        if entity_type == "warden":
            add("warden_roster", 2, "subject entity type is warden")
        elif entity_type == "lover":
            add("lover_relationships", 2, "subject entity type is lover")
        elif entity_type in {"familiar_species", "familiar_nest"}:
            add("familiars", 4, f"subject entity type is {entity_type}")
        elif entity_type == "event":
            add("events", 8, "subject entity type is a game event")
        elif entity_type == "ranking":
            add("rankings", 8, "subject entity type is a ranking")

    return scores


def _classify(scores: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ranked = sorted(
        (
            {"domain_id": key, "score": value["score"], "reasons": value["reasons"]}
            for key, value in scores.items()
            if value["score"] >= 4
        ),
        key=lambda item: (-item["score"], item["domain_id"]),
    )
    if not ranked:
        return {
            "assignment_status": "unclassified",
            "primary_candidate": None,
            "secondary_candidates": [],
            "candidates": [],
        }

    top = ranked[0]
    second_score = ranked[1]["score"] if len(ranked) > 1 else 0
    clear_winner = top["score"] >= 8 and top["score"] - second_score >= 2
    if clear_winner:
        status = "proposed"
        primary = top["domain_id"]
        secondary = [
            item["domain_id"] for item in ranked[1:]
            if item["score"] >= 7 and item["domain_id"] != primary
        ]
    elif len(ranked) > 1 and top["score"] - second_score < 2:
        status = "ambiguous"
        primary = None
        secondary = []
    else:
        status = "weak_signal"
        primary = None
        secondary = []

    for item in ranked:
        if item["score"] >= 10 and (item is top or clear_winner):
            item["confidence_band"] = "high_signal"
        elif item["score"] >= 7:
            item["confidence_band"] = "medium_signal"
        else:
            item["confidence_band"] = "weak_signal"

    return {
        "assignment_status": status,
        "primary_candidate": primary,
        "secondary_candidates": secondary,
        "candidates": ranked[:5],
    }


def _fact_audit_row(
    fact: dict[str, Any],
    entities: dict[str, dict[str, Any]],
    source_ids: set[str],
) -> dict[str, Any]:
    entity_id = str(fact.get("subject_entity_id") or "")
    entity = entities.get(entity_id)
    body = " ".join(
        _flatten(fact.get(key))
        for key in (
            "subject", "subject_ru", "predicate", "predicate_ru",
            "value", "value_ru", "category",
        )
    )
    scores = _candidate_scores(body, category=str(fact.get("category") or ""), entity=entity)
    classification = _classify(scores)
    refs = [str(item) for item in (fact.get("source_ids") or [])]
    missing_sources = sorted(set(refs) - source_ids)
    stat_mentions = sorted({
        token.casefold()
        for token in ("Dominance", "Power", "Strength")
        if re.search(r"\b" + token + r"\b", body, re.I)
    })
    flags = []
    if not entity_id or not entity:
        flags.append("UNRESOLVED_SUBJECT_ENTITY")
    if not refs:
        flags.append("MISSING_SOURCE_REFERENCE")
    if missing_sources:
        flags.append("UNKNOWN_SOURCE_ID")
    if len(stat_mentions) >= 2:
        flags.append("MULTIPLE_STAT_TERMS_REVIEW")
    if classification["assignment_status"] == "ambiguous":
        flags.append("AMBIGUOUS_DOMAIN")
    if classification["assignment_status"] == "unclassified":
        flags.append("NO_DOMAIN_SIGNAL")
    if classification["assignment_status"] == "weak_signal":
        flags.append("WEAK_DOMAIN_SIGNAL")
    if len(classification["candidates"]) >= 2:
        strong = [x for x in classification["candidates"] if x["score"] >= 8]
        if len(strong) >= 2:
            flags.append("POSSIBLE_CROSS_DOMAIN")
    return {
        "record_type": "fact",
        "fact_id": str(fact.get("fact_id") or ""),
        "subject": fact.get("subject"),
        "subject_entity_id": entity_id or None,
        "subject_entity_type": entity.get("entity_type") if entity else None,
        "predicate": fact.get("predicate"),
        "category": fact.get("category"),
        "status": fact.get("status"),
        "observed_at": fact.get("observed_at"),
        "game_version": fact.get("game_version"),
        "source_ids": refs,
        "missing_source_ids": missing_sources,
        "evidence_locator_available": False,
        "stat_terms": stat_mentions,
        **classification,
        "review_status": "unreviewed",
        "classification_method": "heuristic",
        "flags": flags,
        "value": fact.get("value"),
        "comment": fact.get("comment") or fact.get("comment_ru") or "",
    }


def _relation_audit_row(
    relation: dict[str, Any],
    entities: dict[str, dict[str, Any]],
    source_ids: set[str],
) -> dict[str, Any]:
    left_id = str(relation.get("from_entity_id") or "")
    right_id = str(relation.get("to_entity_id") or "")
    left, right = entities.get(left_id), entities.get(right_id)
    body = " ".join(
        str(relation.get(key) or "")
        for key in ("from_entity", "to_entity", "type")
    )
    endpoint_text = " ".join(
        " ".join(str(entity.get(key) or "") for key in ("entity_id", "entity_type", "name", "name_ru"))
        for entity in (left, right) if entity
    )
    scores = _candidate_scores(body + " " + endpoint_text)
    classification = _classify(scores)
    refs = [str(item) for item in (relation.get("source_ids") or [])]
    flags = []
    if relation.get("from_resolution", {}).get("status") != "resolved":
        flags.append("UNRESOLVED_FROM_ENTITY")
    if relation.get("to_resolution", {}).get("status") != "resolved":
        flags.append("UNRESOLVED_TO_ENTITY")
    if left is None or right is None:
        flags.append("MISSING_ENDPOINT_ENTITY")
    if not refs:
        flags.append("MISSING_SOURCE_REFERENCE")
    if set(refs) - source_ids:
        flags.append("UNKNOWN_SOURCE_ID")
    if classification["assignment_status"] == "ambiguous":
        flags.append("AMBIGUOUS_DOMAIN")
    if classification["assignment_status"] == "unclassified":
        flags.append("NO_DOMAIN_SIGNAL")
    if classification["assignment_status"] == "weak_signal":
        flags.append("WEAK_DOMAIN_SIGNAL")
    return {
        "record_type": "relation",
        "relation_id": str(relation.get("relation_id") or ""),
        "from_entity_id": left_id or None,
        "from_entity_type": left.get("entity_type") if left else None,
        "to_entity_id": right_id or None,
        "to_entity_type": right.get("entity_type") if right else None,
        "relation_type": relation.get("type"),
        "status": relation.get("status"),
        "source_ids": refs,
        **classification,
        "review_status": "unreviewed",
        "classification_method": "heuristic",
        "flags": flags,
        "comment": relation.get("comment") or "",
    }


def audit_package(package_path: str | Path) -> dict[str, Any]:
    root = Path(package_path).expanduser().resolve()
    manifest_doc = _load_object(root, "manifest.json")
    _, sources = _load_items(root, "sources.json")
    _, entity_rows = _load_items(root, "entities.json")
    facts_doc, facts = _load_items(root, "facts.json")
    relations_doc, relations = _load_items(root, "relations.json")

    entities = {
        str(item["entity_id"]): item
        for item in entity_rows if item.get("entity_id")
    }
    source_ids = {
        str(item["source_id"])
        for item in sources if item.get("source_id")
    }
    fact_rows = [_fact_audit_row(item, entities, source_ids) for item in facts]
    relation_rows = [_relation_audit_row(item, entities, source_ids) for item in relations]

    manifest = manifest_doc
    declared = {
        "sources": manifest.get("sources"),
        "entities": manifest.get("entities"),
        "facts": manifest.get("facts"),
        "relations": manifest.get("relations"),
    }
    actual = {
        "sources": len(sources),
        "entities": len(entity_rows),
        "facts": len(facts),
        "relations": len(relations),
    }
    manifest_mismatches = {
        key: {"declared": declared[key], "actual": actual[key]}
        for key in actual if declared[key] != actual[key]
    }
    package_declared_facts = facts_doc.get("count")
    if package_declared_facts != len(facts):
        manifest_mismatches["facts_file_count"] = {
            "declared": package_declared_facts, "actual": len(facts)
        }
    package_declared_relations = relations_doc.get("count")
    if package_declared_relations != len(relations):
        manifest_mismatches["relations_file_count"] = {
            "declared": package_declared_relations, "actual": len(relations)
        }
    domain_counts = Counter(
        row["primary_candidate"] or row["assignment_status"]
        for row in fact_rows
    )
    flag_counts = Counter(flag for row in fact_rows for flag in row["flags"])
    summary = {
        "audit_version": "nocturne-domain-audit/1",
        "snapshot_date": manifest.get("snapshot_date"),
        "package_schema_version": facts_doc.get("schema_version"),
        "read_only": True,
        "writes_to_source_package": False,
        "writes_to_sqlite": False,
        "runtime_or_personality_touched": False,
        "counts": {
            "sources": len(sources),
            "entities": len(entity_rows),
            "facts": len(facts),
            "relations": len(relations),
        },
        "manifest_mismatches": manifest_mismatches,
        "fact_assignment_status": dict(Counter(row["assignment_status"] for row in fact_rows)),
        "fact_primary_candidate_counts": dict(domain_counts),
        "fact_flag_counts": dict(flag_counts),
        "relation_assignment_status": dict(Counter(row["assignment_status"] for row in relation_rows)),
        "facts_without_source_refs": sum(not row["source_ids"] for row in fact_rows),
        "facts_with_missing_source_ids": sum(bool(row["missing_source_ids"]) for row in fact_rows),
        "facts_without_resolved_subject": sum("UNRESOLVED_SUBJECT_ENTITY" in row["flags"] for row in fact_rows),
        "facts_with_no_domain_signal": sum(row["assignment_status"] == "unclassified" for row in fact_rows),
        "facts_with_weak_domain_signal": sum(row["assignment_status"] == "weak_signal" for row in fact_rows),
        "facts_ambiguous": sum(row["assignment_status"] == "ambiguous" for row in fact_rows),
        "relations_without_domain_signal": sum(row["assignment_status"] == "unclassified" for row in relation_rows),
        "policy": (
            "All assignments are heuristic proposals with review_status=unreviewed. "
            "No candidate is imported or used by runtime retrieval."
        ),
    }
    return {
        "summary": summary,
        "facts": fact_rows,
        "relations": relation_rows,
    }


def write_audit_report(report: dict[str, Any], output_dir: str | Path) -> dict[str, str]:
    root = Path(output_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    outputs = {
        "summary": root / "audit_summary.json",
        "facts_jsonl": root / "fact_domain_audit.jsonl",
        "facts_csv": root / "fact_domain_audit.csv",
        "relations_jsonl": root / "relation_domain_audit.jsonl",
        "relations_csv": root / "relation_domain_audit.csv",
    }
    outputs["summary"].write_text(
        json.dumps(report["summary"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    for key in ("facts", "relations"):
        prefix = "facts" if key == "facts" else "relations"
        rows = report[key]
        outputs[f"{prefix}_jsonl"].write_text(
            "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
            encoding="utf-8",
        )
        fieldnames = sorted({name for row in rows for name in row})
        with outputs[f"{prefix}_csv"].open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                serializable = {
                    name: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
                    for name, value in row.items()
                }
                writer.writerow(serializable)
    return {key: str(path) for key, path in outputs.items()}


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create a read-only domain review queue for a NOCTURNE knowledge package."
    )
    parser.add_argument("--package", required=True, help="Directory containing the five knowledge package JSON files.")
    parser.add_argument("--output-dir", required=True, help="Directory for generated audit reports; source package is not modified.")
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        report = audit_package(args.package)
        outputs = write_audit_report(report, args.output_dir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(2, f"domain audit failed: {exc}\n")
    print(json.dumps({"summary": report["summary"], "outputs": outputs}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
