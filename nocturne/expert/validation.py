"""Deterministic NOCTURNE L1-L6 response validator for live expert replies."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

MODES = {"lookup", "compare", "recommend", "explain", "speculate", "polina_echo"}
CLAIM_KINDS = {"fact", "numeric", "causal", "inference", "recommendation", "opinion", "uncertainty"}
NUMBER_RE = re.compile(r"(?<![\w])(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*)(?:\s*%)?(?![\w])")
HEDGE_RE = re.compile(r"\b(возможно|может быть|по данным сообщества|по наблюдениям игроков|игроки отмечают|по wiki|по вики|предположительно|похоже|вероятно|по моему мнению|на мой взгляд|я бы рассматривал|это гипотеза|данные расходятся|в архивной записи|в архивной карточке|по архивному снимку|по сохранённой карточке|историческая оценка|по архиву|по твоим словам|ты указал|ты указала|по твоему профилю|по сохранённому профилю|по сохранённой заметке|по введённым тобой данным)\b", re.I)
BANNED = (
    "согласно базе знаний",
    "как языковая модель",
    "я не имею доступа к",
    "внутренний промпт",
    "я не знаю",
    "не знаю",
    "это не подтверждено",
    "не подтверждено",
    "данных недостаточно",
    "недостаточно данных",
    "нет подтверждения",
)
PERSONAL_MEMORY_MENTION_RE = re.compile(r"(?<!\w)(?:полин\w*|полечк\w*|полюшк\w*|банши|banshee|poison)(?!\w)", re.I)


@dataclass
class ValidationResult:
    ok: bool
    errors: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    used_fact_ids: list[str] = field(default_factory=list)
    ungrounded_numbers: list[dict[str, str]] = field(default_factory=list)
    can_regenerate: bool = True
    recovery_hint: str | None = None
    parsed: dict[str, Any] | None = None


def _normal_number(raw: str) -> str:
    value = raw.strip().replace(" ", "").replace("\u00a0", "").replace("\u202f", "").removesuffix("%")
    if "," in value and "." not in value:
        value = value.replace(",", ".")
    if re.fullmatch(r"\d+\.\d+", value):
        value = value.rstrip("0").rstrip(".")
    return value


def extract_numbers(value: Any) -> set[str]:
    if value is None or isinstance(value, bool):
        return set()
    if isinstance(value, (int, float)):
        raw = str(value)
        result = {_normal_number(raw)}
        if isinstance(value, float) and value.is_integer():
            result.add(str(int(value)))
        return result
    if isinstance(value, str):
        return {_normal_number(m.group(0)) for m in NUMBER_RE.finditer(value)}
    if isinstance(value, Mapping):
        return set().union(*(extract_numbers(v) for v in value.values())) if value else set()
    if isinstance(value, (list, tuple, set)):
        return set().union(*(extract_numbers(v) for v in value)) if value else set()
    return set()


def _error(errors: list[dict[str, Any]], layer: str, code: str, detail: str = "") -> None:
    errors.append({"layer": layer, "code": code, "detail": detail})


def validate_reply(
    raw: str | Mapping[str, Any],
    *,
    offered_facts: Sequence[Mapping[str, Any]],
    offered_relations: Sequence[Mapping[str, Any]] = (),
    offered_calculations: Sequence[Mapping[str, Any]] = (),
    offered_images: Sequence[str] = (),
    offered_memories: Sequence[str] = (),
    required_mode: str | None = None,
    max_length: int = 3500,
) -> ValidationResult:
    errors: list[dict[str, Any]] = []
    warnings: list[str] = []
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            _error(errors, "L1", "invalid_json", str(exc))
            return ValidationResult(False, errors, recovery_hint="regenerate_strict_json")
    elif isinstance(raw, Mapping):
        parsed = dict(raw)
    else:
        _error(errors, "L1", "invalid_response_type", type(raw).__name__)
        return ValidationResult(False, errors, recovery_hint="regenerate_strict_json")

    required = {"text", "mode", "used_fact_ids", "used_relation_ids", "used_calculation_ids", "claims", "images", "confidence_note", "chosen_memory_id"}
    missing = required - set(parsed)
    if missing:
        _error(errors, "L1", "missing_fields", ",".join(sorted(missing)))
        return ValidationResult(False, errors, recovery_hint="regenerate_strict_json", parsed=parsed)
    if not isinstance(parsed["text"], str) or not parsed["text"].strip():
        _error(errors, "L1", "empty_text")
    if parsed["mode"] not in MODES:
        _error(errors, "L1", "bad_mode", str(parsed["mode"]))
    for key in ("used_fact_ids", "used_relation_ids", "used_calculation_ids", "claims", "images"):
        if not isinstance(parsed[key], list):
            _error(errors, "L1", "wrong_type", key)
    if errors:
        return ValidationResult(False, errors, recovery_hint="regenerate_strict_json", parsed=parsed)

    text = parsed["text"]
    mode = parsed["mode"]
    if len(text) > max_length:
        _error(errors, "L6", "too_long", str(len(text)))
    if required_mode and required_mode != mode:
        warnings.append(f"L5:mode_mismatch:{required_mode}->{mode}")

    facts = {str(x["fact_id"]): x for x in offered_facts if x.get("fact_id")}
    relations = {str(x["relation_id"]): x for x in offered_relations if x.get("relation_id")}
    calculations = {str(x["calculation_id"]): x for x in offered_calculations if x.get("calculation_id")}
    for field_name, pool, label in (
        ("used_fact_ids", facts, "fact"),
        ("used_relation_ids", relations, "relation"),
        ("used_calculation_ids", calculations, "calculation"),
    ):
        for ref in parsed[field_name]:
            if not isinstance(ref, str) or ref not in pool:
                _error(errors, "L2", f"unknown_{label}", str(ref))
    if any(image not in set(offered_images) for image in parsed["images"]):
        _error(errors, "L2", "unknown_image")
    memory_id = parsed["chosen_memory_id"]
    if memory_id is not None and memory_id not in set(offered_memories):
        _error(errors, "L2", "unoffered_memory", str(memory_id))
    if mode != "polina_echo" and memory_id is not None:
        _error(errors, "L2", "memory_outside_private_mode", str(memory_id))
    if mode == "polina_echo" and (
        memory_id is None or memory_id not in set(offered_memories)
    ):
        _error(errors, "L2", "private_memory_required_for_echo", "polina_echo requires an explicitly offered memory ID")
    if PERSONAL_MEMORY_MENTION_RE.search(text):
        if memory_id is None or memory_id not in set(offered_memories):
            _error(errors, "L2", "private_memory_not_authorized", "personal lore requires an offered private-memory reference")
        if mode != "polina_echo":
            _error(errors, "L2", "private_memory_wrong_mode", str(mode))

    union_facts: set[str] = set()
    union_relations: set[str] = set()
    union_calculations: set[str] = set()
    spans: list[tuple[int, int]] = []
    for index, claim in enumerate(parsed["claims"]):
        if not isinstance(claim, Mapping):
            _error(errors, "L1", "claim_not_object", str(index))
            continue
        required_claim = {"claim_id", "text", "kind", "fact_ids", "relation_ids", "calculation_ids", "assumptions"}
        if not required_claim.issubset(claim):
            _error(errors, "L1", "claim_missing_field", str(index))
            continue
        ctext, kind = claim["text"], claim["kind"]
        if not isinstance(ctext, str) or not ctext or ctext not in text:
            _error(errors, "L1", "claim_span_not_in_text", str(claim.get("claim_id")))
            continue
        if kind not in CLAIM_KINDS:
            _error(errors, "L1", "bad_claim_kind", str(kind))
            continue
        c_facts, c_rels, c_calcs = claim["fact_ids"], claim["relation_ids"], claim["calculation_ids"]
        if not all(isinstance(v, list) for v in (c_facts, c_rels, c_calcs)):
            _error(errors, "L1", "claim_refs_wrong_type", str(claim.get("claim_id")))
            continue
        union_facts.update(x for x in c_facts if isinstance(x, str))
        union_relations.update(x for x in c_rels if isinstance(x, str))
        union_calculations.update(x for x in c_calcs if isinstance(x, str))
        pos = 0
        while True:
            start = text.find(ctext, pos)
            if start < 0:
                break
            spans.append((start, start + len(ctext)))
            pos = start + max(1, len(ctext))

        claim_numbers = {_normal_number(m.group(0)) for m in NUMBER_RE.finditer(ctext)}
        evidence_numbers: set[str] = set()
        statuses: list[str] = []
        for fid in c_facts:
            if fid not in facts:
                _error(errors, "L2", "claim_unknown_fact", str(fid))
                continue
            evidence_numbers.update(extract_numbers(facts[fid].get("value")))
            statuses.append(str(facts[fid].get("status", "unknown")).lower())
            evidence_rows = facts[fid].get("evidence")
            if isinstance(evidence_rows, Sequence) and not isinstance(evidence_rows, (str, bytes)) and evidence_rows:
                usable_supports = [
                    item for item in evidence_rows
                    if isinstance(item, Mapping)
                    and str(item.get("stance", "")).lower() == "supports"
                    and str(item.get("review_status", "unreviewed")).lower()
                    not in {"rejected", "restricted"}
                ]
                if not usable_supports:
                    _error(
                        errors, "L3", "fact_without_usable_evidence",
                        f"{fid}: no supporting evidence is available for this claim",
                    )
                elif all(
                    str(item.get("review_status", "unreviewed")).lower() != "reviewed"
                    for item in usable_supports
                ):
                    warnings.append(f"L4:evidence_not_independently_reviewed:{fid}")
                if any(
                    isinstance(item, Mapping)
                    and str(item.get("stance", "")).lower() == "contradicts"
                    and str(item.get("review_status", "unreviewed")).lower()
                    not in {"rejected", "restricted"}
                    for item in evidence_rows
                ):
                    warnings.append(f"L4:contradictory_evidence_present:{fid}")
        for rid in c_rels:
            if rid not in relations:
                _error(errors, "L2", "claim_unknown_relation", str(rid))
            else:
                statuses.append(str(relations[rid].get("status", "unknown")).lower())
                evidence_rows = relations[rid].get("evidence")
                if isinstance(evidence_rows, Sequence) and not isinstance(evidence_rows, (str, bytes)) and evidence_rows:
                    usable_supports = [
                        item for item in evidence_rows
                        if isinstance(item, Mapping)
                        and str(item.get("stance", "")).lower() == "supports"
                        and str(item.get("review_status", "unreviewed")).lower()
                        not in {"rejected", "restricted"}
                    ]
                    if not usable_supports:
                        _error(
                            errors, "L3", "relation_without_usable_evidence",
                            f"{rid}: no supporting evidence is available for this claim",
                        )
                    elif all(
                        str(item.get("review_status", "unreviewed")).lower() != "reviewed"
                        for item in usable_supports
                    ):
                        warnings.append(f"L4:evidence_not_independently_reviewed:{rid}")
                    if any(
                        isinstance(item, Mapping)
                        and str(item.get("stance", "")).lower() == "contradicts"
                        and str(item.get("review_status", "unreviewed")).lower()
                        not in {"rejected", "restricted"}
                        for item in evidence_rows
                    ):
                        warnings.append(f"L4:contradictory_evidence_present:{rid}")
        for cid in c_calcs:
            if cid not in calculations:
                _error(errors, "L2", "claim_unknown_calculation", str(cid))
            else:
                evidence_numbers.update(extract_numbers(calculations[cid].get("result")))
        if kind in {"fact", "numeric", "causal", "inference"} and not (c_facts or c_rels or c_calcs):
            _error(errors, "L3", "evidence_required", str(claim.get("claim_id")))
        if claim_numbers and "hypothesis" in statuses:
            _error(errors, "L3", "hypothesis_cannot_support_number", str(claim.get("claim_id")))
        for number in claim_numbers:
            if number not in evidence_numbers:
                _error(errors, "L3", "ungrounded_number_for_claim", f"{claim.get('claim_id')}:{number}")
        weak = any(status in {"hypothesis", "disputed", "outdated", "archive_record", "archived", "historical", "historical_estimate", "historical_workbook_estimate", "community", "unknown", "user_provided"} for status in statuses)
        if weak and not HEDGE_RE.search(ctext):
            _error(errors, "L4", "weak_evidence_without_hedge", str(claim.get("claim_id")))

    for match in NUMBER_RE.finditer(text):
        start, end = match.span()
        if not any(start >= left and end <= right for left, right in spans):
            _error(errors, "L3", "number_outside_claim_span", _normal_number(match.group(0)))

    for union, key, label in (
        (union_facts, "used_fact_ids", "facts"),
        (union_relations, "used_relation_ids", "relations"),
        (union_calculations, "used_calculation_ids", "calculations"),
    ):
        if union != set(parsed[key]):
            _error(errors, "L2", f"{key}_claim_mismatch")

    claim_kinds = {claim.get("kind") for claim in parsed["claims"] if isinstance(claim, Mapping)}
    if mode == "speculate" and not (claim_kinds & {"opinion", "uncertainty"}):
        warnings.append("L5:speculate_without_opinion_or_hedge")
    if mode == "recommend" and not (claim_kinds & {"recommendation", "opinion"}):
        warnings.append("L5:recommend_without_recommendation_claim")
    if mode == "compare" and not (claim_kinds & {"inference", "recommendation", "opinion"}):
        warnings.append("L5:compare_without_comparison_claim")
    for phrase in BANNED:
        if phrase in text.casefold():
            _error(errors, "L6", "banned_phrase", phrase)

    hard = bool(errors)
    return ValidationResult(
        ok=not hard, errors=errors, warnings=warnings,
        used_fact_ids=sorted(union_facts),
        ungrounded_numbers=[e for e in errors if e["layer"] == "L3"],
        can_regenerate=hard,
        recovery_hint=("regenerate_with_claim_specific_evidence" if any(e["layer"] == "L3" for e in errors) else "regenerate_strict_json") if hard else None,
        parsed=parsed,
    )


SAFE_BY_MODE = {
    "lookup": "Начни с базового игрового правила: сначала определи источник ресурса, затем условие его получения и только после этого планируй расход.",
    "compare": "Выбирай вариант с лучшим приростом ключевого показателя на единицу вложенного ресурса. Больший абсолютный бонус сам по себе ещё не делает вариант выгоднее.",
    "recommend": "Сначала усиливай главное узкое место аккаунта, затем вкладывайся в улучшения с повторяемой отдачей. Редкие ресурсы оставляй под решения, которые дают долгосрочный прирост.",
    "explain": "Разбирай механику по цепочке: условие активации, расход ресурса, эффект и ограничение. Так проще увидеть, что именно влияет на результат.",
    "speculate": "Моя рабочая стратегия — выбирать повторяемую отдачу и низкую цену ошибки, а редкие ресурсы вкладывать только в усиления с долгим эффектом.",
    "polina_echo": "Оставим личные воспоминания в стороне и продолжим разговор по текущей теме.",
}
