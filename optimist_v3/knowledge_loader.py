"""Load curated, source-attributed persona knowledge packs."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Final

_PACKS: Final[dict[str, str]] = {
    "optimist": "optimist_product_delivery.json",
    "pessimist": "critical_reasoning.json",
    "humor": "humor_playbook.json",
    "mafia_host": "mafia_online_rules.json",
    "pyramid_specialist": "pyramid_financial_models.json",
    "optimist_noir": "songwriting_prosody.json",
}


@lru_cache(maxsize=6)
def load_persona_knowledge(persona_id: str) -> str:
    """Return only the curated context and source list for a known persona."""
    filename = _PACKS.get(persona_id)
    if filename is None:
        return ""
    path = Path(__file__).parent / "knowledge" / filename
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    context = payload.get("prompt_context")
    if not isinstance(context, str) or not context.strip():
        return ""
    sources = payload.get("sources", [])
    source_lines = []
    if isinstance(sources, list):
        for item in sources:
            if isinstance(item, dict):
                title = str(item.get("title") or "").strip()
                url = str(item.get("url") or "").strip()
                note = str(item.get("note") or "").strip()
                if title and url.startswith("https://"):
                    suffix = f" — {note}" if note else ""
                    source_lines.append(f"- {title}: {url}{suffix}")

    result = ["КУРИРОВАННЫЕ СПРАВОЧНЫЕ ЗНАНИЯ ДЛЯ ЛИЧНОСТИ:", context.strip()]

    # Structured ruleset variants and dataset provenance are part of the actual
    # prompt context too; keeping them only in JSON metadata would make the model
    # unaware of exact role tables, license caveats and per-platform differences.
    variants = payload.get("variants", [])
    variant_lines = []
    if isinstance(variants, list):
        for variant in variants:
            if not isinstance(variant, dict):
                continue
            variant_id = str(variant.get("id") or "").strip()
            label = str(variant.get("label") or variant_id).strip()
            notes = str(variant.get("notes") or "").strip()
            observed = variant.get("observed_rules")
            line = f"- {label} [{variant_id}]"
            if notes:
                line += f": {notes}"
            if isinstance(observed, dict):
                serialized = json.dumps(observed, ensure_ascii=False, sort_keys=True)
                line += f"\n  Параметры: {serialized}"
            variant_lines.append(line)
    if variant_lines:
        result.append("СТРУКТУРИРОВАННЫЕ ВАРИАНТЫ И ПРАВИЛА:\n" + "\n".join(variant_lines))

    dataset_notes = payload.get("dataset_notes", [])
    dataset_lines = []
    if isinstance(dataset_notes, list):
        for item in dataset_notes:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            license_name = str(item.get("license") or "license not stated").strip()
            use = str(item.get("use") or "").strip()
            url = str(item.get("url") or "").strip()
            line = f"- {name} (license: {license_name})"
            if use:
                line += f": {use}"
            if url.startswith("https://"):
                line += f" Source: {url}"
            dataset_lines.append(line)
    if dataset_lines:
        result.append("КОРПУСЫ И ОГРАНИЧЕНИЯ ИХ ИСПОЛЬЗОВАНИЯ:\n" + "\n".join(dataset_lines))

    if source_lines:
        result.append(
            "ИСТОЧНИКИ ДЛЯ СПРАВКИ (это curated references, не заявление о проверке в реальном времени):\n"
            + "\n".join(source_lines)
        )
    return "\n\n".join(result)
