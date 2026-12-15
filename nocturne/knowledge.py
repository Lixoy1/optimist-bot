"""Game data loader, character cards and local guide retrieval."""
from __future__ import annotations

import base64
import gzip
import html
import io
import json
import logging
import re
from urllib.parse import quote, urlparse
from collections import Counter
from pathlib import Path
from typing import Any

import aiohttp
from PIL import Image, UnidentifiedImageError

from .store import SQLiteStore

log = logging.getLogger(__name__)

ATTRIBUTE_NAMES = {
    "strength": "Сила",
    "allure": "Харизма",
    "intellect": "Интеллект",
    "spirit": "Воля",
}

IMAGE_SOURCE_BASE = (
    "https://raw.githubusercontent.com/Lixoy1/"
    "Vampire-Dominion-Calculator/d125061b0ece7019dd95c5e0371cb007703d5ce3/assets/icons"
)
MAX_REMOTE_IMAGE_BYTES = 3_000_000
IMAGE_TIMEOUT = aiohttp.ClientTimeout(total=18, connect=6)

GUIDE_STOP_WORDS = {
    "и", "а", "но", "или", "в", "во", "на", "за", "по", "из", "к", "ко",
    "с", "со", "у", "от", "до", "при", "для", "о", "об", "про", "это",
    "этот", "эта", "эти", "как", "что", "где", "когда", "почему", "зачем",
    "мне", "мой", "моя", "мои", "твой", "твоя", "твои", "он", "она", "они",
    "ли", "же", "бы", "быть", "есть", "можно", "нужно", "стоит", "игра",
    "игре", "игры", "игровой", "игровая", "игровые", "гайд", "гайда",
}

GUIDE_SUFFIXES = (
    "иями", "ями", "ами", "иями", "ского", "скому", "ского", "остью",
    "иями", "евыми", "овыми", "ыми", "ими", "его", "ого", "ему", "ому",
    "ую", "юю", "ая", "яя", "ое", "ее", "ые", "ие", "ый", "ий", "ой",
    "ей", "ам", "ям", "ах", "ях", "ов", "ев", "ом", "ем", "ою", "ею",
    "а", "я", "ы", "и", "е", "у", "ю", "о",
)

GUIDE_QUERY_EXPANSIONS = (
    (r"\b(сильнее|сильный|сильная|мощнее|мощный|мощная)\b",
     "сила мощь боевая мощь боевая сила power strength combat"),
    (r"\b(прокач|развив|качат|влож|инвестир)\w*",
     "развитие развитие смотрителя таланты ресурсы приоритеты progression upgrade investment"),
    (r"\b(лучше|выгоднее|эффективнее|оптимальн)\w*",
     "сравнение эффективность приоритет стратегия выгода эффективность comparison strategy"),
    (r"\b(рейтинг|рейтинги|ранг|топ)\w*",
     "рейтинги рейтинг таблица лидеров соревнование событие ranking leaderboard competition"),
    (r"\b(партнер|партнеры|партнёр|партнёры|любовник|любовница)\w*",
     "партнер близость влечение доверие кровные узы lover intimacy attraction bond"),
    (r"(кровн\w*\s+уз|красн\w*\s+уз)",
     "кровные узы scarlet bonds attribute bonus"),
)

GUIDE_INTENT_TERMS = {
    "ranking": (
        "рейтинг рейтинги рейтинговый событие события событиями прогноз прогнозы "
        "завтра послезавтра предстоящий календарь расписание копить накопить "
        "ресурсы запас подготовить траты межсерверный "
        "ranking rankings event events forecast schedule tomorrow preparation stockpile"
    ),
    "warden": (
        "смотрители смотрителя талант таланты развитие развивать прокачка "
        "прокачивать приоритеты атрибуты сила харизма интеллект воля "
        "warden wardens talent talents development priority"
    ),
    "lover": (
        "партнер партнеры близость влечение кровные узы привязанность "
        "lover lovers intimacy attraction bond"
    ),
    "daily": (
        "ежедневные задания дейлики активность престиж награды daily tasks"
    ),
    "general": (
        "механика механики игровые системы конклав сад фамильяры питомцы "
        "mechanics systems conclave courtyard familiars pets"
    ),
}


class GameKnowledge:
    def __init__(self, data_dir: Path, assets_dir: Path, store: SQLiteStore):
        self.data_dir = data_dir
        self.assets_dir = assets_dir
        self._asset_cache = assets_dir / "cache"
        self.store = store
        self._data: dict[str, list[dict[str, Any]]] = {}
        self._aliases = self._load_json("aliases_ru.json", default={})
        self._names = self._load_json("names_ru.json", default={})
        source_registry = self._load_json("sources.json", default={})
        self._sources = source_registry.get("sources", []) if isinstance(source_registry, dict) else []
        manifest = self._load_json("catalogue_manifest.json", default={})
        self._catalogue_source = (
            manifest.get("data_source", {}) if isinstance(manifest, dict) else {}
        )
        for kind in (
            "wardens", "lovers", "items", "familiars", "pets", "collections", "events",
            "warden_promotes", "conclave_levels", "courtyard_levels",
            "lover_presence_levels",
        ):
            value = self._load_json(f"{kind}.json", default=[])
            self._data[kind] = value if isinstance(value, list) else []
        self._data["limits"] = self._load_json("limits.json", default={})
        self._names_en = self._load_json("names_en.json", default={})
        self._asset_cache.mkdir(parents=True, exist_ok=True)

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

    @staticmethod
    def _stem_token(value: str) -> str:
        token = value.casefold().replace("ё", "е")
        if not token.isalpha():
            return token
        if re.search(r"[а-я]", token):
            for suffix in sorted(set(GUIDE_SUFFIXES), key=len, reverse=True):
                if token.endswith(suffix) and len(token) - len(suffix) >= 4:
                    return token[:-len(suffix)]
        else:
            for suffix in ("ing", "ers", "er", "ed", "es", "s"):
                if token.endswith(suffix) and len(token) - len(suffix) >= 4:
                    return token[:-len(suffix)]
        return token

    @classmethod
    def _word_tokens(cls, value: str, *, remove_stop_words: bool = False) -> list[str]:
        words = re.findall(r"[a-zа-яё0-9]+", (value or "").casefold())
        result = []
        for word in words:
            if word.isdigit():
                continue
            stem = cls._stem_token(word)
            if remove_stop_words and (word in GUIDE_STOP_WORDS or stem in GUIDE_STOP_WORDS):
                continue
            if len(stem) >= 2:
                result.append(stem)
        return result

    def _entity_names(self, kind: str, row: dict[str, Any]) -> list[str]:
        return [
            str(row.get("id", "")),
            str(row.get("name", "")),
            str(row.get("name_ru", "")),
            self._display_name(kind, row),
            *self._aliases_for(kind, str(row.get("name", ""))),
        ]

    def find_entity(self, kind: str, query: str) -> dict[str, Any] | None:
        rows = self._data.get(kind, [])
        needle = self._normalise(query)
        if not needle:
            return None
        for row in rows:
            if any(self._normalise(name) == needle for name in self._entity_names(kind, row) if name):
                return row

        query_tokens = self._word_tokens(query)
        if query_tokens:
            needle_stem = "".join(query_tokens)
            stem_matches = []
            for row in rows:
                for name in self._entity_names(kind, row):
                    if name and "".join(self._word_tokens(name)) == needle_stem:
                        stem_matches.append(row)
                        break
            if len(stem_matches) == 1:
                return stem_matches[0]

        matches = []
        for row in rows:
            names = self._entity_names(kind, row)
            if any(needle in self._normalise(name) for name in names if name):
                matches.append(row)
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _safe_relative_asset(value: str) -> Path | None:
        # Asset paths are sourced from the bundled game catalogue, never from user input.
        candidate = Path(value.replace("\\", "/"))
        if candidate.is_absolute() or not candidate.parts or any(part in {"..", "."} for part in candidate.parts):
            return None
        if candidate.suffix.lower() not in {".webp", ".png", ".jpg", ".jpeg"}:
            return None
        return candidate

    def _image_relative_path(
        self,
        kind: str,
        entity: dict[str, Any],
        gender: str = "male",
    ) -> Path | None:
        if kind == "lovers":
            gender = "female" if gender in {"female", "женский", "ж"} else "male"
            keys = (f"icon_path_{gender}", "icon_path_male", "icon_path_female", "icon_path")
        else:
            keys = ("icon_path",)
        for key in keys:
            value = entity.get(key)
            if value:
                relative = self._safe_relative_asset(str(value))
                if relative:
                    return relative
        return None

    def image_for(
        self,
        kind: str,
        entity: dict[str, Any],
        gender: str = "male",
    ) -> Path | None:
        relative = self._image_relative_path(kind, entity, gender)
        if not relative:
            return None
        candidate = (self.assets_dir / relative).resolve()
        try:
            candidate.relative_to(self.assets_dir.resolve())
        except ValueError:
            return None
        if candidate.is_file():
            return candidate

        # Cached Telegram-friendly JPEG created from the original WebP/PNG.
        cached = (self._asset_cache / relative).with_suffix(".jpg").resolve()
        try:
            cached.relative_to(self._asset_cache.resolve())
        except ValueError:
            return None
        return cached if cached.is_file() else None

    async def ensure_image(
        self,
        kind: str,
        entity: dict[str, Any],
        gender: str = "male",
    ) -> Path | None:
        local = self.image_for(kind, entity, gender)
        if local and local.is_file():
            return local

        relative = self._image_relative_path(kind, entity, gender)
        if not relative:
            return None

        cached = (self._asset_cache / relative).with_suffix(".jpg").resolve()
        try:
            cached.relative_to(self._asset_cache.resolve())
        except ValueError:
            return None
        if cached.is_file():
            return cached

        url = f"{IMAGE_SOURCE_BASE}/{quote(relative.as_posix(), safe='/._-')}"
        try:
            async with aiohttp.ClientSession(timeout=IMAGE_TIMEOUT) as session:
                async with session.get(url) as response:
                    if response.status != 200:
                        log.warning("Game portrait not found (%s): HTTP %s", relative, response.status)
                        return None
                    content_length = response.headers.get("Content-Length")
                    if content_length and int(content_length) > MAX_REMOTE_IMAGE_BYTES:
                        log.warning("Game portrait exceeds cache limit: %s", relative)
                        return None
                    chunks = bytearray()
                    async for chunk in response.content.iter_chunked(64 * 1024):
                        chunks.extend(chunk)
                        if len(chunks) > MAX_REMOTE_IMAGE_BYTES:
                            log.warning("Game portrait exceeds cache limit: %s", relative)
                            return None
                    raw = bytes(chunks)

            # Validate and normalize to JPEG, since Telegram sendPhoto is most reliable with JPEG.
            with Image.open(io.BytesIO(raw)) as image:
                image.load()
                if image.width > 4096 or image.height > 4096 or image.width < 32 or image.height < 32:
                    log.warning("Unexpected game portrait dimensions: %s", relative)
                    return None
                converted = image.convert("RGB")
                cached.parent.mkdir(parents=True, exist_ok=True)
                converted.save(cached, format="JPEG", quality=90, optimize=True)
            return cached
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError, UnidentifiedImageError) as exc:
            log.warning("Could not cache game portrait %s: %s", relative, exc)
            return None

    def _display_name(self, kind: str, entity: dict[str, Any]) -> str:
        original = str(entity.get("name", "Неизвестный персонаж"))
        localized = entity.get("name_ru")
        if localized:
            return str(localized)
        name_section = {"wardens": "warden", "lovers": "lover", "items": "item"}.get(kind, kind)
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
                by_attribute: dict[str, list[int]] = {}
                for talent in talents:
                    attr = str(talent.get("attribute", ""))
                    if attr in ATTRIBUTE_NAMES:
                        by_attribute.setdefault(attr, []).append(
                            int(talent.get("stars", 0) or 0)
                        )
                lines.append("\n<b>Таланты по атрибутам</b>")
                for attr in ("strength", "allure", "intellect", "spirit"):
                    stars = sorted(by_attribute.get(attr, []), reverse=True)
                    if stars:
                        breakdown = " + ".join(f"{value}★" for value in stars)
                        total = sum(stars)
                        lines.append(
                            f"• {ATTRIBUTE_NAMES[attr]}: {breakdown} = {total}★ суммарно"
                        )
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
        elif kind == "items":
            category = str(entity.get("category") or "")
            tags = entity.get("tags") or []
            if category:
                lines.append("Категория: " + html.escape(category))
            if tags:
                lines.append("Теги: " + ", ".join(html.escape(str(tag)) for tag in tags[:8]))
            if entity.get("description"):
                lines.append("\n" + html.escape(str(entity["description"])))
        lines.append("\n<i>Справочник из архивного снимка калькулятора. Баланс текущей версии игры может отличаться.</i>")
        source_link = self._catalogue_source_link()
        if source_link:
            repository, revision, imported_on = source_link
            href = html.escape(f"{repository.rstrip('/')}/tree/{revision}", quote=True)
            lines.append(
                f'\n<a href="{href}">Источник каталога</a> · ревизия '
                f'<code>{html.escape(revision[:12])}</code> · снимок {html.escape(imported_on or "дата не указана")}'
            )
        return "\n".join(lines)[:3900]

    def find_entities_in_text(self, text: str, limit: int = 4) -> list[tuple[str, dict[str, Any]]]:
        """Resolve catalogue names in Russian case forms without guessing ambiguous matches."""
        haystack = self._word_tokens(text)
        raw_text = (text or "").casefold()
        if not haystack and not re.search(r"(?<!\d)\d{3,}(?!\d)", raw_text):
            return []
        found: list[tuple[str, dict[str, Any]]] = []
        seen: set[tuple[str, int]] = set()

        for kind in ("wardens", "lovers", "items"):
            for entity in self._data.get(kind, []):
                entity_id = int(entity.get("id", 0) or 0)
                identity = (kind, entity_id)
                if identity in seen:
                    continue
                matched = bool(re.search(
                    r"(?<!\d)" + re.escape(str(entity_id)) + r"(?!\d)",
                    raw_text,
                ))
                for candidate in self._entity_names(kind, entity):
                    if matched:
                        break
                    candidate_tokens = self._word_tokens(candidate)
                    if not candidate_tokens or len(candidate_tokens) > len(haystack):
                        continue
                    width = len(candidate_tokens)
                    for offset in range(len(haystack) - width + 1):
                        if haystack[offset:offset + width] == candidate_tokens:
                            matched = True
                            break
                    if matched:
                        break
                if matched:
                    found.append((kind, entity))
                    seen.add(identity)
                    if len(found) >= max(1, limit):
                        return found
        return found

    def format_entity_context(self, text: str) -> str:
        matches = self.find_entities_in_text(text)
        if not matches:
            return ""
        provenance = self._catalogue_source_link()
        provenance_text = ""
        if provenance:
            repository, revision, imported_on = provenance
            provenance_text = (
                f" Источник: {repository}, ревизия {revision[:12]}, снимок {imported_on or 'дата не указана'}."
            )
        blocks = [
            "СОВПАДЕНИЯ В ЛОКАЛЬНОМ КАТАЛОГЕ ИГРЫ. Это статические записи архива, "
            "а не текущее состояние аккаунта игрока:" + provenance_text
        ]
        for kind, entity in matches:
            card = self.character_card(kind, entity)
            plain = re.sub(r"<[^>]+>", "", card)
            plain = html.unescape(plain)
            blocks.append(f"[{kind}]\n{plain}")
        return "\n\n".join(blocks)

    @classmethod
    def _expanded_guide_tokens(cls, query: str) -> set[str]:
        """Expand common player phrasing into related game-mechanic vocabulary."""
        tokens = set(cls._word_tokens(query, remove_stop_words=True))
        raw = (query or "").casefold().replace("ё", "е")
        for pattern, expansion in GUIDE_QUERY_EXPANSIONS:
            if re.search(pattern, raw, flags=re.IGNORECASE):
                tokens.update(cls._word_tokens(expansion, remove_stop_words=True))
        return tokens

    @classmethod
    def _extract_relevant_excerpt(
        cls,
        body: str,
        query_tokens: set[str],
        *,
        max_chars: int = 1800,
        max_paragraphs: int = 4,
    ) -> str:
        """Pick relevant passages from anywhere in a guide instead of truncating its beginning."""
        raw_paragraphs = [
            part.strip()
            for part in re.split(r"\n\s*\n", str(body or ""))
            if part.strip()
        ]
        paragraphs: list[str] = []
        for paragraph in raw_paragraphs:
            if len(paragraph) > 1400:
                # Imported pages sometimes arrive as one huge paragraph. Split those
                # into sentences so a relevant middle section can still be retrieved.
                sentences = re.split(r"(?<=[.!?])\s+(?=[A-ZА-ЯЁ0-9])", paragraph)
                paragraphs.extend(piece.strip() for piece in sentences if piece.strip())
            else:
                paragraphs.append(paragraph)

        if not paragraphs:
            return ""

        ranked: list[tuple[float, int]] = []
        for index, paragraph in enumerate(paragraphs):
            paragraph_tokens = set(cls._word_tokens(paragraph, remove_stop_words=True))
            hits = query_tokens & paragraph_tokens
            if not hits:
                continue
            heading_bonus = 1.5 if paragraph.lstrip().startswith("#") else 0.0
            ranked.append((len(hits) * 2.0 + heading_bonus, index))

        if not ranked:
            selected = list(range(min(2, len(paragraphs))))
        else:
            selected_indices: set[int] = set()
            for _, index in sorted(ranked, key=lambda item: (-item[0], item[1]))[:max_paragraphs]:
                selected_indices.add(index)
                # Keep the immediately preceding Markdown heading with its paragraph.
                if index > 0 and paragraphs[index - 1].lstrip().startswith("#"):
                    selected_indices.add(index - 1)
            selected = sorted(selected_indices)

        excerpt_parts: list[str] = []
        used = 0
        for index in selected:
            part = paragraphs[index]
            separator = "\n\n" if excerpt_parts else ""
            remaining = max_chars - used - len(separator)
            if remaining <= 0:
                break
            if len(part) > remaining:
                part = part[:remaining].rstrip()
            excerpt_parts.append(separator + part)
            used += len(separator) + len(part)
            if used >= max_chars:
                break
        return "".join(excerpt_parts).strip()

    def _guide_intent(self, query: str) -> str | None:
        text = (query or "").casefold().replace("ё", "е")
        entity_kinds = {kind for kind, _ in self.find_entities_in_text(query, limit=8)}
        asks_about_build = bool(re.search(
            r"(как|стоит ли|кого|кого лучше|чем лучше|что лучше|кто сильнее|сильнее|"
            r"сравни|сравнение|прокач|развити|талант|приоритет|билд|стратег|"
            r"выгоднее|кого выбрать|кого развивать)",
            text,
        ))
        if re.search(
            r"(рейтинг|рейтинги|ранг|топ игроков|событи|прогноз|завтра|послезавтра|"
            r"предстоящ|расписани|календар|ranking|forecast|leaderboard)",
            text,
        ):
            return "ranking"
        if re.search(
            r"(близост|влечени|кровн\w*\s+уз|партнер|партнёр|любовник|"
            r"lover|intimac|attract|bond)",
            text,
        ):
            return "lover"
        if re.search(r"(ежеднев|задан|дейлик|престиж|daily task)", text):
            return "daily"
        if re.search(
            r"(смотрител|warden|талант|приоритет|сильнее|мощн|боевая сила|атрибут)",
            text,
        ):
            return "warden"
        if asks_about_build and "wardens" in entity_kinds:
            return "warden"
        if asks_about_build and "lovers" in entity_kinds:
            return "lover"
        if re.search(
            r"(конклав|механик|игровые систем|фамильяр|питом|гильди|арен|"
            r"кров|ресурс|courtyard|conclave|guild|arena)",
            text,
        ):
            return "general"
        return None

    def search_guides(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Hybrid lexical/topic retrieval with relevant passages selected from full documents."""
        query = (query or "").strip()
        if not query or re.search(
            r"посмотри на скриншот игры|определи, что на нем показано", query, re.I
        ):
            return []

        query_tokens = self._expanded_guide_tokens(query)
        intent = self._guide_intent(query)
        entity_matches = self.find_entities_in_text(query, limit=8)
        entity_tokens: set[str] = set()
        for kind, entity in entity_matches:
            for name in self._entity_names(kind, entity):
                entity_tokens.update(self._word_tokens(name, remove_stop_words=True))

        if not intent and len(query_tokens) < 2:
            return []

        intent_tokens = (
            set(self._word_tokens(
                GUIDE_INTENT_TERMS[intent], remove_stop_words=True
            ))
            if intent else set()
        )
        retrieval_tokens = query_tokens | intent_tokens

        try:
            rows = self.store.connection.execute(
                "SELECT title,body,source,category,updated_at FROM knowledge_documents"
            ).fetchall()
        except Exception:
            log.exception("Could not read the local game knowledge index")
            return []

        ranked: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            doc = dict(row)
            title_text = str(doc.get("title") or "")
            body_text = str(doc.get("body") or "")
            headings = " ".join(
                re.findall(r"^#+\s+(.+)$", body_text, flags=re.MULTILINE)
            )
            title_tokens = set(self._word_tokens(
                title_text + " " + headings, remove_stop_words=True
            ))
            body_token_list = self._word_tokens(body_text, remove_stop_words=True)
            body_tokens = set(body_token_list)
            searchable_tokens = title_tokens | body_tokens

            query_title_hits = query_tokens & title_tokens
            query_body_hits = query_tokens & body_tokens
            intent_title_hits = intent_tokens & title_tokens
            intent_body_hits = intent_tokens & body_tokens
            entity_hits = entity_tokens & searchable_tokens

            if intent:
                intent_hits = intent_title_hits | intent_body_hits
                if not intent_hits:
                    continue
                # A broad topic match is useful only when the document also touches
                # the user's actual subject, or a named entity in that question.
                if query_tokens and not (
                    query_title_hits or query_body_hits or entity_hits
                ):
                    continue
                score = (
                    4.2 * len(query_title_hits)
                    + 2.1 * len(query_body_hits)
                    + 2.0 * len(intent_title_hits)
                    + 0.85 * len(intent_body_hits)
                    + 3.2 * len(entity_hits)
                )
            else:
                if not query_title_hits and len(query_body_hits) < 2:
                    continue
                score = 4.2 * len(query_title_hits) + 2.1 * len(query_body_hits)

            if score <= 0:
                continue

            doc["relevance_score"] = round(score, 2)
            doc["matched_terms"] = sorted(
                query_title_hits | query_body_hits | intent_title_hits
                | intent_body_hits | entity_hits
            )[:16]
            doc["excerpt"] = self._extract_relevant_excerpt(
                body_text, retrieval_tokens, max_chars=1800
            )
            ranked.append((score, doc))

        ranked.sort(
            key=lambda item: (
                -item[0],
                str(item[1].get("title") or "").casefold(),
            )
        )
        return [
            doc for _, doc in ranked[:max(1, min(int(limit), 6))]
        ]

    def _catalogue_source_link(self) -> tuple[str, str, str] | None:
        source = self._catalogue_source
        repository = str(source.get("repository") or "").strip()
        revision = str(source.get("ref") or "").strip()
        imported_on = str(source.get("imported_on") or "").strip()
        parsed = urlparse(repository)
        if parsed.scheme != "https" or not parsed.netloc or not revision:
            return None
        return repository, revision, imported_on

    def format_entity_source_citation_html(self, text: str) -> str:
        if not self.find_entities_in_text(text):
            return ""
        source = self._catalogue_source_link()
        if not source:
            return ""
        repository, revision, imported_on = source
        url = html.escape(f"{repository.rstrip('/')}/tree/{revision}", quote=True)
        date_text = f" · снимок {html.escape(imported_on)}" if imported_on else ""
        return (
            "\n\n<b>Источник карточек:</b> "
            f'<a href="{url}">архив игрового калькулятора</a> · '
            f'ревизия <code>{html.escape(revision[:12])}</code>{date_text}.'
        )

    def format_guide_source_citations_html(self, docs: list[dict[str, Any]]) -> str:
        """Render deterministic Telegram citations for the retrieved guide documents."""
        source_registry = {
            str(item.get("id")): item
            for item in self._sources
            if isinstance(item, dict) and item.get("id")
        }
        seen: set[tuple[str, str]] = set()
        lines: list[str] = []
        for doc in docs[:4]:
            title = str(doc.get("title") or "Материал")
            raw_source = str(doc.get("source") or "")
            source_type = str(doc.get("category") or "локальный материал")
            trust = ""
            url = ""
            if raw_source.startswith("external:"):
                source_id = raw_source.removeprefix("external:")
                source = source_registry.get(source_id, {})
                if not isinstance(source, dict):
                    source = {}
                if not source:
                    version = self.store.get_latest_knowledge_version(source_id)
                    if version:
                        source = {
                            "title": version.get("title"),
                            "url": version.get("source_url"),
                            "source_type": version.get("source_type"),
                            "trust": version.get("trust"),
                            "notes": (
                                "Сохранённая выдержка из живого поиска. Проверяй оригинал, "
                                "дату и соответствие текущей версии игры."
                            ),
                        }
                source_type = str(source.get("source_type") or source_type)
                trust = str(source.get("trust") or "")
                candidate_url = str(source.get("url") or "").strip()
                parsed = urlparse(candidate_url)
                if parsed.scheme in {"https", "http"} and parsed.netloc:
                    url = candidate_url
                citation_label = str(source.get("title") or title)
            else:
                citation_label = f"{title} · {raw_source or 'локальная библиотека'}"
            identity = (citation_label, url)
            if identity in seen:
                continue
            seen.add(identity)
            escaped_label = html.escape(citation_label)
            if url:
                escaped_label = (
                    f'<a href="{html.escape(url, quote=True)}">{escaped_label}</a>'
                )
            details = [html.escape(source_type)]
            if trust:
                details.append(f"доверие: {html.escape(trust)}")
            lines.append("• " + escaped_label + " · " + ", ".join(details))
        if not lines:
            return ""
        return "\n\n<b>Материалы по теме:</b>\n" + "\n".join(lines)

    def format_guide_context(self, docs: list[dict[str, Any]]) -> str:
        blocks = []
        source_registry = {
            str(item.get("id")): item
            for item in self._sources
            if isinstance(item, dict) and item.get("id")
        }
        for doc in docs:
            excerpt = str(doc.get("excerpt") or doc.get("body") or "")[:1800]
            raw_source = str(doc.get("source") or "")
            metadata = ""
            if raw_source.startswith("external:"):
                source_id = raw_source.removeprefix("external:")
                source = source_registry.get(source_id, {})
                if not isinstance(source, dict):
                    source = {}
                if not source:
                    version = self.store.get_latest_knowledge_version(source_id)
                    if version:
                        source = {
                            "title": version.get("title"),
                            "url": version.get("source_url"),
                            "source_type": version.get("source_type"),
                            "trust": version.get("trust"),
                            "notes": (
                                "Сохранённая выдержка из живого поиска; оригинал и актуальность "
                                "необходимо проверять по дате и версии игры."
                            ),
                        }
                source_type = str(source.get("source_type") or doc.get("category", "unknown"))
                if source_type in {"developer", "official_store"}:
                    officiality = "официальный источник разработчика или магазин приложений"
                elif source_type == "official_community":
                    officiality = (
                        "официальная площадка сообщества; проверяй автора конкретной публикации: "
                        "сообщение игрока не является заявлением разработчика"
                    )
                else:
                    officiality = "сторонний/пользовательский источник; не является официальной документацией разработчика"
                source_notes = str(source.get("notes") or "").strip()
                notes_text = f"\nОговорка источника: {source_notes}" if source_notes else ""
                metadata = (
                    f"\nТип источника: {source_type}"
                    f"\nУровень доверия: {source.get('trust', 'не оценён')}"
                    f"\nОфициальность: {officiality}"
                    f"\nURL: {source.get('url', '')}"
                    f"{notes_text}"
                )
            score = doc.get("relevance_score")
            matched = doc.get("matched_terms") or []
            relevance = (
                f"\nРелевантность поиска: {score}; совпадения: {', '.join(map(str, matched[:12]))}"
                if score is not None else ""
            )
            blocks.append(
                f"Источник: {raw_source}{metadata}\nМатериал: {doc['title']}\n"
                f"Категория: {doc['category']}{relevance}\nРелевантный фрагмент:\n{excerpt}"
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
