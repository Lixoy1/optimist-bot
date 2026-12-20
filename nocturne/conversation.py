"""Deterministic intent and media resolution for natural NOCTURNE dialogue.

The resolver is deliberately conservative: it may omit an image when the target is
ambiguous, but it must never substitute an unrelated character or item.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence


VISUAL_REQUEST_RE = re.compile(
    r"(?:"
    r"\b(?:покаж\w*|пришл\w*|скинь\w*|кинь\w*|дай\s+фото|хочу\s+увидеть)\b"
    r"|\bкак\s+выгляд\w*\b"
    r"|\b(?:фото|фотографи\w*|портрет|изображени\w*|картинк\w*|иконк\w*|значок\w*)\b"
    r")",
    re.IGNORECASE,
)

BOOK_REQUEST_RE = re.compile(r"(?:книг\w*|book\w*)", re.IGNORECASE)
TALENT_MATERIAL_REQUEST_RE = re.compile(
    r"(?:свитк\w*|рукопис\w*|талант\w*|scroll\w*|script\w*)",
    re.IGNORECASE,
)

AUTO_CHARACTER_PORTRAIT_RE = re.compile(
    r"(?:"
    r"расскаж\w*\s+(?:мне\s+)?(?:о|про)\b"
    r"|кто\s+(?:такой|такая)\b"
    r"|что\s+за\s+(?:смотрител\w*|персонаж\w*|геро\w*)\b"
    r"|что\s+(?:лить|вложить|качать|прокачать)\s+(?:в|на)\b"
    r"|как\s+(?:качать|развивать|прокачивать)\b"
    r"|какие\s+у\s+него\s+таланты\b"
    r")",
    re.IGNORECASE,
)

CONTEXTUAL_FOLLOWUP_RE = re.compile(
    r"(?:"
    r"^\s*(?:а|и|ну\s+а)\s+"
    r"|\b(?:его|ее|её|ему|ей|ним|ней|их|этот|эта|это|эти|такой|такая|такое)\b"
    r"|\b(?:там|тут|туда|дальше|теперь|потом|после\s+этого)\b"
    r")",
    re.IGNORECASE,
)

ATTRIBUTE_NAMES_RU = {
    "strength": "Сила",
    "allure": "Харизма",
    "intellect": "Интеллект",
    "spirit": "Воля",
}


@dataclass(frozen=True)
class MediaTarget:
    """A catalogue entity whose image can safely be sent in the current turn."""

    kind: str
    entity: Mapping[str, Any]
    explicit: bool
    purpose: str
    note: str = ""


def is_contextual_followup(text: str) -> bool:
    """Recognize short, referential turns that need the active dialogue subject."""
    value = (text or "").strip()
    if not value:
        return False
    return bool(CONTEXTUAL_FOLLOWUP_RE.search(value))


def _catalogue_matches(knowledge: Any, text: str) -> list[tuple[str, Mapping[str, Any]]]:
    try:
        matches = knowledge.find_entities_in_text(text, limit=8)
    except (AttributeError, TypeError, ValueError):
        return []
    result = []
    seen = set()
    for kind, entity in matches:
        if not isinstance(entity, Mapping):
            continue
        identity = (str(kind), str(entity.get("id") or entity.get("entity_id") or entity.get("name") or ""))
        if identity in seen:
            continue
        seen.add(identity)
        result.append((str(kind), entity))
    return result


def _one_match(
    matches: Sequence[tuple[str, Mapping[str, Any]]],
    accepted_kinds: set[str],
) -> tuple[str, Mapping[str, Any]] | None:
    selected = [(kind, entity) for kind, entity in matches if kind in accepted_kinds]
    return selected[0] if len(selected) == 1 else None


def _recent_character_subject(
    knowledge: Any,
    history: Sequence[Mapping[str, Any]],
) -> tuple[str, Mapping[str, Any]] | None:
    """Recover one recent Warden/Lover from dialogue, preferring the user's subject.

    In a group without transcript opt-in, history may intentionally contain only
    the exact NOCTURNE message the player replied to. That bot message is valid
    fallback context; unrelated member messages are never consulted.
    """
    for role in ("user", "assistant"):
        user_turns = 0
        for item in reversed(list(history or [])[-12:]):
            if not isinstance(item, Mapping) or item.get("role") != role:
                continue
            if role == "user":
                user_turns += 1
            content = str(item.get("content") or "").strip()
            if not content:
                if role == "user" and user_turns >= 3:
                    break
                continue
            matches = _catalogue_matches(knowledge, content)
            wardens = [(kind, entity) for kind, entity in matches if kind == "wardens"]
            lovers = [(kind, entity) for kind, entity in matches if kind == "lovers"]
            # A user question naming one Warden remains authoritative even if
            # the answer also mentions that Warden's linked Lover.
            if len(wardens) == 1:
                return wardens[0]
            if len(wardens) > 1:
                return None
            if len(lovers) == 1:
                return lovers[0]
            if len(lovers) > 1:
                return None
            if role == "user" and user_turns >= 3:
                break
    return None


def _recent_media_kind(history: Sequence[Mapping[str, Any]]) -> str | None:
    """Remember the last clearly named visual object/category in this dialogue."""
    for item in reversed(list(history or [])[-8:]):
        if not isinstance(item, Mapping) or item.get("role") not in {"user", "assistant"}:
            continue
        content = str(item.get("content") or "")
        if BOOK_REQUEST_RE.search(content):
            return "book"
        if re.search(r"(?:свитк\w*|рукопис\w*)", content, re.IGNORECASE):
            return "talent"
        if re.search(r"(?:портрет\w*|фото\w*|изображени\w*|картинк\w*)", content, re.IGNORECASE):
            return "portrait"
    return None


def _book_for_character(
    knowledge: Any,
    character: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Choose a representative attribute book only for a single clear primary attribute."""
    attributes = character.get("attributes")
    if not isinstance(attributes, (list, tuple)):
        return None
    primary = [str(value).casefold() for value in attributes if str(value).casefold() in ATTRIBUTE_NAMES_RU]
    if len(set(primary)) != 1:
        return None
    attribute = primary[0]
    try:
        books = knowledge.list_items({"book"})
    except (AttributeError, TypeError, ValueError):
        return None
    matches = [
        item for item in books
        if isinstance(item, Mapping)
        and attribute in {
            str(tag).casefold() for tag in (item.get("tags") or [])
        }
    ]
    if not matches:
        return None
    # The lowest catalogue ID is a representative icon for this attribute.
    # It is captioned as an example, not as a recommendation to spend that tier.
    matches.sort(key=lambda item: int(item.get("id", 0) or 0))
    return matches[0]


def resolve_media_target(
    knowledge: Any,
    user_text: str,
    history: Sequence[Mapping[str, Any]] | None = None,
) -> MediaTarget | None:
    """Resolve the one useful image for a turn without crossing entity types.

    Explicit image requests can target a named character/item or an implicit
    book belonging to the Warden discussed immediately before. Character portraits
    may also accompany clear character lookup/build questions. Unrelated or
    ambiguous context deliberately produces no image.
    """
    text = (user_text or "").strip()
    if not text:
        return None

    explicit = bool(VISUAL_REQUEST_RE.search(text))
    current_matches = _catalogue_matches(knowledge, text)

    # A book request is typed before resolving its subject. Never fall back to
    # the last character portrait simply because that character was mentioned.
    if explicit and BOOK_REQUEST_RE.search(text):
        direct_book = _one_match(current_matches, {"items"})
        if direct_book and str(direct_book[1].get("category") or "") == "book":
            return MediaTarget("items", direct_book[1], True, "book", "exact")
        subject = _one_match(current_matches, {"wardens", "lovers"})
        if subject is None:
            subject = _recent_character_subject(knowledge, history or [])
        if subject is None:
            return None
        book = _book_for_character(knowledge, subject[1])
        if book is None:
            return None
        attribute = next(
            str(value).casefold()
            for value in (subject[1].get("attributes") or [])
            if str(value).casefold() in ATTRIBUTE_NAMES_RU
        )
        return MediaTarget(
            "items",
            book,
            True,
            "book",
            f"representative_{attribute}",
        )

    if explicit:
        direct_item = _one_match(current_matches, {"items"})
        if direct_item:
            return MediaTarget("items", direct_item[1], True, "item", "exact")
        character = _one_match(current_matches, {"wardens", "lovers"})
        if character:
            kind, entity = character
            return MediaTarget(kind, entity, True, "portrait", "exact")

        recent_kind = _recent_media_kind(history or [])
        subject = _recent_character_subject(knowledge, history or [])
        if recent_kind == "book" and subject:
            book = _book_for_character(knowledge, subject[1])
            if book is not None:
                attribute = next(
                    str(value).casefold()
                    for value in (subject[1].get("attributes") or [])
                    if str(value).casefold() in ATTRIBUTE_NAMES_RU
                )
                return MediaTarget(
                    "items", book, True, "book", f"representative_{attribute}"
                )
        # A visual follow-up without a typed recent item inherits a character
        # portrait only when the nearby conversation has one unambiguous subject.
        if subject:
            kind, entity = subject
            return MediaTarget(kind, entity, True, "portrait", "context")
        return None

    # An unrequested portrait is useful only on clear character-focused turns.
    if AUTO_CHARACTER_PORTRAIT_RE.search(text):
        character = _one_match(current_matches, {"wardens", "lovers"})
        if character:
            kind, entity = character
            return MediaTarget(kind, entity, False, "portrait", "contextual")

    return None
