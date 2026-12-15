"""Game data loader, character cards and local guide retrieval."""
from __future__ import annotations

import base64
import gzip
import html
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .store import SQLiteStore

ATTRIBUTE_NAMES = {
    "strength": "Сила",
    "allure": "Харизма",
    "intellect": "Интеллект",
    "spirit": "Воля",
}


class GameKnowledge:
    def __init__(self, data_dir: Path, assets_dir: Path, store: SQLiteStore):
        self.data_dir = data_dir
        self.assets_dir = assets_dir
        self.store = store
        self._data: dict[str, list[dict[str, Any]]] = {}
        self._aliases = self._load_json("aliases_ru.json", default={})
        self._names = self._load_json("names_ru.json", default={})
        for kind in ("wardens", "lovers", "items", "familiars", "pets", "collections", "events"):
            value = self._load_json(f"{kind}.json", default=[])
            self._data[kind] = value if isinstance(value, list) else []

    def _load_json(self, filename: str, *, default: Any) -> Any:
        # A plain JSON file overrides the compact archived snapshot.
        path = self.data_dir / filename
        if path.exists():
            try:
                with path.open("r", encoding="utf-8") as file:
                    return json.load(file)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                return default

        # The repository stores the verified card fields as gzip+base64 so the
        # game catalogue stays compact in Git. It is decoded locally at startup.
        archive_name = f"{Path(filename).stem}.min.json.gz.b64"
        archive_path = self.data_dir / "archive" / archive_name
        if archive_path.exists():
            try:
                encoded = archive_path.read_text(encoding="ascii").strip()
                raw = gzip.decompress(base64.b64decode(encoded, validate=True))
                return json.loads(raw.decode("utf-8"))
            except (OSError, UnicodeDecodeError, ValueError, gzip.BadGzipFile, json.JSONDecodeError):
                return default
        return default

    @staticmethod
    def _normalise(value: str) -> str:
        return re.sub(r"[\s_-]+", "", value.strip().casefold().replace("ё", "е"))

    def _aliases_for(self, kind: str, name: str) -> list[str]:
        block = self._aliases.get(kind, {}) if isinstance(self._aliases, dict) else {}
        values = block.get(name, []) if isinstance(block, dict) else []
        if isinstance(values, str):
            return [values]
        return [str(value) for value in values] if isinstance(values, list) else []

    def find_entity(self, kind: str, query: str) -> dict[str, Any] | None:
        rows = self._data.get(kind, [])
        needle = self._normalise(query)
        if not needle:
            return None
        for row in rows:
            names = [
                str(row.get("id", "")),
                str(row.get("name", "")),
                str(row.get("name_ru", "")),
                self._display_name(kind, row),
                *self._aliases_for(kind, str(row.get("name", ""))),
            ]
            if any(self._normalise(name) == needle for name in names if name):
                return row
        matches = []
        for row in rows:
            names = [
                str(row.get("name", "")),
                str(row.get("name_ru", "")),
                *self._aliases_for(kind, str(row.get("name", ""))),
            ]
            if any(needle in self._normalise(name) for name in names if name):
                matches.append(row)
        return matches[0] if len(matches) == 1 else None

    def image_for(self, kind: str, entity: dict[str, Any]) -> Path | None:
        keys = (
            ("icon_path",) if kind == "wardens" else
            ("icon_path_male", "icon_path_female", "icon_path") if kind == "lovers" else
            ("icon_path",)
        )
        for key in keys:
            relative = entity.get(key)
            if relative:
                candidate = (self.assets_dir / str(relative)).resolve()
                try:
                    candidate.relative_to(self.assets_dir.resolve())
                except ValueError:
                    continue
                if candidate.is_file():
                    return candidate
        return None

    def _display_name(self, kind: str, entity: dict[str, Any]) -> str:
        original = str(entity.get("name", "Неизвестный персонаж"))
        localized = entity.get("name_ru")
        if localized:
            return str(localized)
        name_section = {"wardens": "warden", "lovers": "lover"}.get(kind, kind)
        names_block = self._names.get(name_section, {}) if isinstance(self._names, dict) else {}
        if isinstance(names_block, dict) and original in names_block:
            return str(names_block[original])
        aliases = self._aliases_for(kind, original)
        if aliases:
            return aliases[0]
        names_block = self._names.get(kind, {}) if isinstance(self._names, dict) else {}
        if isinstance(names_block, dict) and original in names_block:
            return str(names_block[original])
        return original.replace("_", " ").title()

    def character_card(self, kind: str, entity: dict[str, Any]) -> str:
        title = self._display_name(kind, entity)
        original = str(entity.get("name", ""))
        entity_id = entity.get("id", "—")
        lines = [f"<b>{html.escape(title)}</b>", f"<i>{html.escape(original)} · ID {html.escape(str(entity_id))}</i>"]

        attrs = entity.get("attributes") or []
        if attrs:
            lines.append("Атрибуты: " + ", ".join(ATTRIBUTE_NAMES.get(a, str(a)) for a in attrs))

        if kind == "wardens":
            talents = entity.get("talents") or []
            if talents:
                totals = Counter()
                for talent in talents:
                    attr = str(talent.get("attribute", ""))
                    totals[attr] += int(talent.get("stars", 0) or 0)
                lines.append("\n<b>Таланты по атрибутам</b>")
                for attr in ("strength", "allure", "intellect", "spirit"):
                    if totals[attr]:
                        lines.append(f"• {ATTRIBUTE_NAMES[attr]}: {totals[attr]}★")
            lover = entity.get("lover") or {}
            if lover.get("name"):
                lines.append(f"\nПартнёр: <b>{html.escape(self._display_name('lovers', lover))}</b>")
            skins = entity.get("skins") or []
            if skins:
                lines.append(f"Обликов в архивной записи: {len(skins)}")
        elif kind == "lovers":
            bonds = entity.get("scarlet_bonds") or []
            if bonds:
                advantages = [
                    ATTRIBUTE_NAMES.get(str(bond.get("attribute")), str(bond.get("attribute")))
                    for bond in bonds if bond.get("is_advantage")
                ]
                if advantages:
                    lines.append("Профильные Кровные узы: " + ", ".join(advantages))
            if entity.get("warden", {}).get("name"):
                lines.append(
                    "Связанный Смотритель: <b>"
                    + html.escape(self._display_name("wardens", entity["warden"]))
                    + "</b>"
                )
        lines.append("\n<i>Данные из локального архива. Текущий баланс игры может отличаться.</i>")
        return "\n".join(lines)[:3900]

    def search_guides(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        return self.store.search_documents(query, limit=limit)

    def format_guide_context(self, docs: list[dict[str, Any]]) -> str:
        blocks = []
        for doc in docs:
            excerpt = str(doc["body"])[:1800]
            blocks.append(
                f"Источник: {doc['source']}\nМатериал: {doc['title']}\n"
                f"Категория: {doc['category']}\nФрагмент:\n{excerpt}"
            )
        return "\n\n---\n\n".join(blocks)

    def ingest_guides(self, guides_dir: Path) -> int:
        if not guides_dir.exists():
            return 0
        count = 0
        for path in sorted(guides_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".md", ".txt"}:
                continue
            try:
                body = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if not body.strip():
                continue
            self.store.index_document(
                title=path.stem,
                body=body[:200_000],
                source=str(path.relative_to(guides_dir)),
                category="guide",
            )
            count += 1
        return count
