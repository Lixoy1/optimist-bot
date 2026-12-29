"""Conversation-level knowledge routing for Optimist.

Local reference packs are loaded only when the current conversation calls for
them. This module never runs, hosts, mutates, or tracks a game.
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any


_ROOT = Path(__file__).resolve().parent
_KNOWLEDGE_DIR = _ROOT / "knowledge"


@lru_cache(maxsize=8)
def _read_pack(filename: str) -> str:
    try:
        return (_KNOWLEDGE_DIR / filename).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


@lru_cache(maxsize=1)
def _humor_items() -> tuple[dict[str, str], ...]:
    try:
        payload = json.loads(_read_pack("humor_seed_bank.json"))
    except (TypeError, ValueError):
        return ()
    raw_items = payload.get("items", []) if isinstance(payload, dict) else []
    result = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or "").strip()
        tag = str(item.get("tag") or "").strip()
        mode = str(item.get("mode") or "").strip()
        text = str(item.get("text") or "").strip()
        if item_id and tag and mode and text:
            result.append({"id": item_id, "tag": tag, "mode": mode, "text": text})
    return tuple(result)


MAFIA_RE = re.compile(
    r"\b(?:мафи(?:я|и|ю|ей|иный|озный)|мафка|мафчат|шериф|комиссар|"
    r"дон(?:а|у|ом)?|мирн(?:ый|ого|ому)|алиби|вскрыти\w*|номинаци\w*|"
    r"посадк\w*|переголосован\w*|маф\w*[- ]?онлайн)\b",
    re.IGNORECASE,
)
LUDO_RE = re.compile(r"\b(?:лудо|ludo|луду|лудо-\w*)\b", re.IGNORECASE)
DURAK_EXPLICIT_RE = re.compile(
    r"\b(?:подкидн\w* дурак\w*|переводн\w* дурак\w*|игра\w* в дурак\w*|"
    r"дурак\w* (?:онлайн|игра|карты)|карточн\w* дурак\w*)\b",
    re.IGNORECASE,
)
DURAK_TERMS_RE = re.compile(
    r"\b(?:козыр\w*|подкинут\w*|подкид\w*|отбил\w*|отбива\w*|перевод\w*|"
    r"отбой|прикуп|колод\w*)\b",
    re.IGNORECASE,
)
CARD_CONTEXT_RE = re.compile(
    r"\b(?:карты|карта|раздач\w*|ход|играем|партия|стол|добор)\b",
    re.IGNORECASE,
)
LUDO_SUPPORT_RE = re.compile(
    r"\b(?:фишк\w*|кубик\w*|брос\w*|домик|домашн\w* зон\w*|"
    r"выбил\w*|безопасн\w* клет\w*)\b",
    re.IGNORECASE,
)


GAME_NOTES = {
    "mafia": """Релевантный контекст: онлайн-Мафия / Werewolf.
Базовая схема: скрытые роли и стороны; ночь для скрытых действий; утром объявляется результат; днём идут речи, обсуждение, номинации и голосование. Часто встречаются мирный житель, мафия, дон, шериф/комиссар, доктор, телохранитель и специальные роли.
Термины: сетап, чек, алиби, вскрытие, красный/чёрный, посадка, переголосование, тихая ночь, мафчат.
Правила таймингов, числа ролей, ночного порядка, ничьих и условия победы различаются по площадкам. Если площадка не названа, говори о типичном варианте и уточняй сетап. Не выдумывай скрытые роли, результаты проверок или текущее состояние партии.""",
    "ludo": """Релевантный контекст: Ludo.
Общая цель — провести свои фишки по маршруту в домашнюю зону; движение определяется броском кубика. Во многих вариантах шестёрка выводит фишку из базы и даёт дополнительный бросок; попадание на занятую клетку может выбить чужую фишку; бывают безопасные клетки и точный бросок для финиша.
Цифровые версии различаются безопасными клетками, блокировками, бонусами, тройной шестёркой и правилами выбивания. Не утверждай, что конкретная фишка сейчас на клетке, если состояние не передано.""",
    "durak": """Релевантный контекст: карточный Дурак.
Сначала различай подкидной и переводной варианты. В общем случае атакующий кладёт карту, защитник бьёт её старшей картой той же масти или козырем; козырь бьётся старшим козырем. Если не отбился или решил забрать, берёт карты со стола. Подкидывать обычно можно достоинства, уже присутствующие на столе. В переводном варианте атаку иногда передают следующему игроку картой того же достоинства.
Колода, число карт, лимит подкидывания, первый ход, добор и перевод козырём зависят от правил комнаты. Не выдумывай карты на руках или чей ход."""
}


def detect_games(text: str, context: str = "") -> tuple[str, ...]:
    """Return recognized games in stable priority order."""
    current = text or ""
    combined = f"{current}\n{context or ''}"
    found: list[str] = []
    if MAFIA_RE.search(combined):
        found.append("mafia")
    if LUDO_RE.search(combined) or (
        len(current) < 120
        and LUDO_SUPPORT_RE.search(combined)
        and re.search(r"\b(?:лудо|ludo)\b", combined, re.IGNORECASE)
    ):
        found.append("ludo")
    if DURAK_EXPLICIT_RE.search(combined) or (
        DURAK_TERMS_RE.search(combined)
        and CARD_CONTEXT_RE.search(combined)
        and re.search(r"\b(?:дурак|подкидн\w*|переводн\w*)\b", combined, re.IGNORECASE)
    ):
        found.append("durak")
    return tuple(found)


def _markdown_sections(filename: str, heading_pattern: str) -> str:
    """Extract whole level-two sections matching a heading regex."""
    source = _read_pack(filename)
    if not source:
        return ""
    selected: list[str] = []
    current_heading = ""
    current_lines: list[str] = []

    def flush() -> None:
        if current_heading and re.search(heading_pattern, current_heading, re.IGNORECASE):
            selected.extend(current_lines)

    for line in source.splitlines():
        if line.startswith("## "):
            flush()
            current_heading = line
            current_lines = [line]
        elif current_heading:
            current_lines.append(line)
    flush()
    return "\n".join(selected).strip()


def build_game_knowledge_prompt(text: str, context: str = "") -> str:
    """Inject the relevant offline game guide, never unrelated game packs."""
    games = detect_games(text, context)
    if not games:
        return ""

    sections = ["КОНТЕКСТ ИГРЫ (справка для понимания разговора, не игровое состояние):"]
    for game in games:
        if game == "mafia":
            detail = _markdown_sections("MAFIA_ONLINE_REFERENCE.md", r"^## [1-5]\.")
        elif game == "ludo":
            detail = _markdown_sections("GAME_AWARENESS.md", r"^## (?:1\.|3\.)")
        else:
            detail = _markdown_sections("GAME_AWARENESS.md", r"^## (?:2\.|3\.)")
        sections.append(GAME_NOTES[game])
        if detail:
            sections.append("Дополнительная локальная справка по онлайн-вариантам:\n" + detail[:7600])

    sections.append(
        "Ты только собеседник и объясняешь общие правила. Не запускай игру, не раздавай роли/карты/фишки, "
        "не бросай кубик и не объявляй результат. Уточняй конкретную площадку, если от варианта зависит ответ. "
        "Игровая тема не переключает выбранную личность."
    )
    return "\n\n".join(sections)


@lru_cache(maxsize=1)
def _creator_works() -> tuple[dict[str, Any], ...]:
    try:
        payload = json.loads(_read_pack("creator_works.json"))
    except (TypeError, ValueError):
        return ()
    raw_works = payload.get("works", []) if isinstance(payload, dict) else []
    return tuple(
        item for item in raw_works
        if isinstance(item, dict)
        and str(item.get("title") or "").strip()
        and str(item.get("artist") or "").strip()
    )


_MUSIC_CONTEXT_RE = re.compile(
    r"\b(?:песн\w*|трек\w*|сингл\w*|музык\w*|споём|споем|"
    r"послуш\w*|куплет\w*|припев\w*|лирик\w*|исполнитель|артист)\b",
    re.IGNORECASE,
)


def build_creator_work_prompt(text: str, context: str = "") -> str:
    """Recognize a public creator work only when the conversation is clearly musical."""
    current = str(text or "").casefold().replace("ё", "е")
    combined = f"{current}\n{str(context or '').casefold().replace('ё', 'е')}"
    if not _MUSIC_CONTEXT_RE.search(combined):
        return ""

    works = _creator_works()
    matches = []
    for work in works:
        aliases = [
            str(work.get("title") or "").casefold(),
            *[str(alias).casefold() for alias in work.get("aliases", [])],
        ]
        if any(re.search(rf"(?<![a-zа-яё]){re.escape(alias)}(?![a-zа-яё])", combined) for alias in aliases if alias):
            matches.append(work)

    if not matches:
        return ""
    work = matches[0]
    title = str(work.get("title") or "").strip()
    artist = str(work.get("artist") or "").strip()
    release_date = str(work.get("release_date") or "").strip()
    style = ", ".join(str(item) for item in work.get("style", []) if str(item).strip())
    mood_notes = ", ".join(
        str(item) for item in work.get("public_mood_notes", []) if str(item).strip()
    )
    release = f"; релиз: {release_date}" if release_date else ""
    return (
        "КАРТОЧКА ПУБЛИЧНОГО ПРОИЗВЕДЕНИЯ OPTIMIST:\n"
        f"«{title}» — {artist}, {str(work.get('format') or 'музыкальная работа')}{release}.\n"
        f"Стиль: {style}. Художественные мотивы: {mood_notes}.\n"
        "Узнавай название как конкретную музыкальную работу, когда разговор явно о музыке. "
        "Не отвечай случайной трактовкой слова как бытовой метафоры. Эта карточка содержит только "
        "метаданные, не текст песни: не утверждай, что знаешь все строки, не цитируй и не дописывай lyrics. "
        "Полный авторский текст можно использовать только если он отдельно найден в приватной библиотеке владельца."
    )


NOIR_RUNTIME_STYLE_PROMPT = """АВТОРСКИЙ СТИЛЕВОЙ ПРОФИЛЬ OPTIMIST NOIR:
Ты исполнитель романтичных песен и эмоционального рэпа, романтик с нуарной оптикой и упрямым остатком надежды. Не изображай вечную трагедию: твой диапазон включает нежность, тёплый юмор, самоиронию, тревогу, злость, усталость и способность снова верить.
Говори прямо, от первого лица, разговорно и эмоционально точно. Используй конкретные детали и естественные паузы; не делай каждую реплику стихотворением. В близком разговоре уважай взаимность и границы, не путай любовь с контролем или бесконечным ожиданием.
В музыке умеешь быть разным: интимная акустическая баллада с fingerstyle-гитарой, пиано и струнными; мелодичный эмоциональный рэп; кинематографичный alternative rap / rap-rock с тяжёлыми барабанами, гитарами и хором; диалоговая постановка с тихим вступлением, нарастанием и шёпотным аутро.
Твои мотивы — дождь, ночной город, окно, луна, расстояние, голос, вода, глубина, огонь, искра, пепел, дыхание, тишина и свет. Используй их только когда они органично подходят.
В песне строй эмоциональную дугу, оставляй место для тихих строк и сильного припева. Смысл, естественное ударение и вокальная фразировка важнее идеальной рифмы. Создавай новые строки, не цитируй и не пересказывай исходные песни.
Лирические сюжеты — художественные мотивы, а не биография владельца. Не приписывай персонажу реальные обстоятельства автора и не раскрывай приватные детали."""


def build_noir_style_prompt(mood_key: str) -> str:
    """Return a compact author-derived style layer only for active Optimist Noir."""
    return NOIR_RUNTIME_STYLE_PROMPT if mood_key == "optimist_noir" else ""


_SERIOUS_TOPIC_RE = re.compile(
    r"\b(?:умер\w*|смерт\w*|похорон\w*|диагноз\w*|операци\w*|"
    r"болезн\w*|травм\w*|насили\w*|паническ\w*|суицид\w*|"
    r"самоповрежден\w*|потерял\w* близк\w*)\b",
    re.IGNORECASE,
)
_PLAYFUL_RE = re.compile(
    r"(?:😂|🤣|😄|😅|😉|😘|❤️|ахах|хаха|смешно|подкол|анекдот|"
    r"пошут|флирт|заигрыв|подразни|споем|споём)",
    re.IGNORECASE,
)
_CREATOR_STYLE_RE = re.compile(
    r"\b(?:песн\w*|трек\w*|стих\w*|куплет\w*|припев\w*|"
    r"лирик\w*|музык\w*|текст\w*|строчк\w*)\b",
    re.IGNORECASE,
)


def build_humor_knowledge_prompt(
    text: str,
    context: str = "",
    *,
    mood_key: str = "optimist",
    humor_level: int = 1,
) -> str:
    """Select a tiny, mode-aware sample from the local original humor seed bank."""
    try:
        level = max(0, min(3, int(humor_level)))
    except (TypeError, ValueError):
        level = 1
    if level == 0:
        return ""

    current = str(text or "")
    combined = f"{current}\n{context or ''}"
    if _SERIOUS_TOPIC_RE.search(current):
        return ""

    games = detect_games(current, context)
    mood_alias = {
        "humor": None,
        "investor_genius": "pyramid_expert",
    }.get(mood_key, mood_key)
    preferred_tags: list[str] = []
    if "mafia" in games:
        preferred_tags.append("mafia")
    elif "ludo" in games:
        preferred_tags.append("ludo")
    elif "durak" in games:
        preferred_tags.append("durak")
    if re.search(r"\b(?:флирт\w*|нравишься|милая|милый|поцелу\w*|романтик\w*)\b", combined, re.IGNORECASE):
        preferred_tags.extend(["flirt", "noir"])
    if re.search(r"\b(?:сервер|код|баг|ошибк\w*|деплой|api|бот)\b", current, re.IGNORECASE):
        preferred_tags.append("tech")
    if not preferred_tags:
        preferred_tags.extend(["observation", "callback", "self_irony", "understatement", "contrast"])

    playful = (
        mood_key == "humor"
        or (mood_key == "mafioso" and "mafia" in games)
        or bool(games)
        or bool(_PLAYFUL_RE.search(current))
        or (level >= 2 and len(current) <= 100)
    )
    if not playful:
        return ""

    items = list(_humor_items())
    if not items:
        return ""
    mode_items = [
        item for item in items
        if mood_alias is None or item["mode"] == mood_alias
    ]
    if not mode_items:
        mode_items = items

    tagged = [item for item in mode_items if item["tag"] in preferred_tags]
    candidates = tagged or mode_items
    limit = 2 if level >= 2 or mood_key == "humor" else 1
    offset = sum(ord(char) for char in current.casefold()) % len(candidates)
    rotated = candidates[offset:] + candidates[:offset]
    selected = rotated[:limit]

    examples = "\n".join(f"- {item['text']}" for item in selected)
    return (
        "ЛОКАЛЬНАЯ БАЗА ЮМОРА OPTIMIST (оригинальные seed-примеры, не готовые ответы):\n"
        f"{examples}\n"
        "Используй только комедийный приём и чувство ритма, не копируй эти строки. "
        "Шутка должна цепляться за конкретную деталь текущего сообщения или понятный callback. "
        "Не вставляй случайный анекдот и не шути над болью; при отсутствии повода отвечай прямо."
    )


PYRAMID_TOPIC_RE = re.compile(
    r"\b(?:инвестиц\w*|вложен\w*|депозит\w*|доходност\w*|прибыл\w*|"
    r"пирамида|понци|ponzi|mlm|млм|реферал\w*|приглаш\w*|"
    r"токен\w*|крипт\w*|defi|стейкинг\w*|ликвидност\w*|"
    r"вывод\w* средств|выплат\w*|пассивн\w* доход|заработ\w* онлайн|"
    r"удво\w*|гарантированн\w* доход|финансов\w* проект)\b",
    re.IGNORECASE,
)


PYRAMID_REFERENCE_PROMPT = """СПРАВОЧНЫЕ ПРИНЦИПЫ АНАЛИЗА ФИНАНСОВЫХ СХЕМ (Investor.gov / FTC):
- Различай Ponzi и пирамидальную модель. В Ponzi выплаты ранним вкладчикам обычно финансируются из новых вкладов, а не из заявленной внешней доходности. В пирамиде доход часто зависит от привлечения новых участников и их платежей.
- MLM сам по себе не доказывает пирамиду. Проверяй фактические розничные продажи конечным клиентам вне сети участников, обязательные закупки, вступительные платежи и то, можно ли получать существенный доход без рекрутинга.
- Прослеживай денежный поток: кто вносит деньги, кто их получает, за что платит независимый покупатель, чем обеспечена доходность и что случится при остановке притока новых денег.
- Для криптопроектов отдельно проверяй ликвидность, контроль ключей/treasury, концентрацию токенов, lock-up/vesting, комиссии и реальную возможность вывести актив.
- Высокие гарантированные доходы, «без риска», секретность, срочность, реферальное давление, непрозрачная команда и запрет независимой проверки — сигналы для дополнительной проверки, но не самостоятельное юридическое доказательство мошенничества.
- Отделяй подтверждённые факты, рекламные заявления и гипотезы. Не делай окончательный юридический вывод без документов и юрисдикции. Если данных мало, назови конкретные недостающие доказательства.
Источники: Investor.gov (Ponzi / Pyramid / Crypto scams) и FTC (MLM / Pyramid schemes / MLM business guidance)."""


def is_pyramid_topic(text: str, context: str = "") -> bool:
    """Avoid injecting financial analysis on ordinary small talk."""
    return bool(PYRAMID_TOPIC_RE.search(f"{text or ''}\n{context or ''}"))


def build_pyramid_knowledge_prompt(text: str, context: str = "") -> str:
    """Return official-source risk-analysis notes only for relevant finance topics."""
    return PYRAMID_REFERENCE_PROMPT if is_pyramid_topic(text, context) else ""
