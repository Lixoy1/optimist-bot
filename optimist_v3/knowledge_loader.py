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
                if title and url.startswith("https://"):
                    source_lines.append(f"- {title}: {url}")
    result = ["КУРИРОВАННЫЕ СПРАВОЧНЫЕ ЗНАНИЯ ДЛЯ ЛИЧНОСТИ:", context.strip()]
    if source_lines:
        result.append("ИСТОЧНИКИ ДЛЯ СПРАВКИ (не заявляй, что проверял их в реальном времени):\n" + "\n".join(source_lines))
    return "\n\n".join(result)
