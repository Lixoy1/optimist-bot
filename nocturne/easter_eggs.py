"""Context-aware NOCTURNE lore engine: the Polina memory and creator banter."""
from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass
from typing import Any


POLINA_NAME_PATTERN = (
    r"(?:полин(?:а|ы|е|у|ой|к\w*|чик\w*)|полин(?!\w)|полиночк\w*|"
    r"полечк\w*|полюшк\w*|polina|polinu|poliny|банши|бэнши|banshee|poison)"
)
POLINA_RE = re.compile(
    rf"(?<!\w){POLINA_NAME_PATTERN}(?!\w)",
    re.IGNORECASE,
)
POLYA_ADDRESS_RE = re.compile(
    r"(?<!\\w)поля(?=$|[!?…:]|,\\s*(?:как|привет|слушай|эй|ну|ты|дела|"
    r"что|чего|играет|тебя|цепляет|скучаю|сказала|написала)\\b|"
    r"\\s+(?:как|привет|слушай|эй|ну|ты|дела|что|чего|сколько|играет|"
    r"игра|тебя|тебе|цепляет|скучаю|сказала|написала|появилась|вернулась|"
    r"помню|снова|опять)\\b)",
    re.IGNORECASE,
)
POLYA_CAPITAL_RE = re.compile(
    r"(?<!\\w)Поля(?=$|[!?…:]|,\\s*(?:как|привет|слушай|эй|ну|ты|дела|"
    r"что|чего|играет|тебя|цепляет|скучаю|сказала|написала)\\b|"
    r"\\s+(?:как|привет|слушай|эй|ну|ты|дела|что|чего|сколько|играет|"
    r"игра|тебя|тебе|цепляет|скучаю|сказала|написала|появилась|вернулась|"
    r"помню|снова|опять)\\b)"
)
CREATOR_RE = re.compile(r"(?<!\w)(?:вася|василий|оптимист|optimist)(?!\w)", re.IGNORECASE)
POLINA_EYES_RE = re.compile(
    r"(?:красив\w*\s+глаз\w*|прекрасн\w*\s+глаз\w*|"
    r"глаз\w*\s+(?:красив\w*|прекрасн\w*))",
    re.IGNORECASE,
)
POLINA_BEAUTY_RE = re.compile(
    r"(?:красив\w*|прекрасн\w*|чарующ\w*|невероятн\w*\s+(?:глаз\w*|взгляд\w*))",
    re.IGNORECASE,
)
MOON_RE = re.compile(
    r"(?<!\w)(?:луна|луны|луне|луну|луной|лунный\s+свет|лунная\s+ночь|moon)(?!\w)",
    re.IGNORECASE,
)
GAME_BLOOD_RE = re.compile(
    r"(?:кров\w*|ресурс\w*|сколько\s+нужно|сколько\s+надо|посчитать|рассчитать|"
    r"уров\w*|смотрител\w*|партнер\w*|калькулятор)",
    re.IGNORECASE,
)
POLINA_PLAYING_RE = re.compile(
    rf"(?:(?:{POLINA_NAME_PATTERN}|поля).{{0,48}}\b(?:играет|начала\s+играть|в\s+игре|игра\s+в)\b|"
    rf"\b(?:играет|начала\s+играть|в\s+игре|игра\s+в)\b.{{0,48}}(?:{POLINA_NAME_PATTERN}|поля))",
    re.IGNORECASE,
)
POLINA_AFFECT_RE = re.compile(
    rf"(?:(?:{POLINA_NAME_PATTERN}|поля).{{0,60}}"
    r"(?:цепля\w*|трога\w*|задевает|нравится|любил\w*|люблю|неравнодуш\w*)|"
    rf"(?:цепля\w*|трога\w*|задевает|любил\w*|люблю|неравнодуш\w*).{{0,60}}"
    rf"(?:{POLINA_NAME_PATTERN}|поля))",
    re.IGNORECASE,
)
OMUT_TITLE_RE = re.compile(r"(?<!\w)Омут(?!\w)")
LUNA_TITLE_RE = re.compile(r"(?<!\w)Луна(?!\w)")
OMUT_RE = re.compile(
    r"(?:как\s+в\s+омут|в\s+омут|омут\w*|падаю\s+в\s+(?:тебя|бездна|него)|"
    r"тонуу+|тону\s+в\s+тебе|бездна\w*)",
    re.IGNORECASE,
)
SWEET_RISK_RE = re.compile(
    r"(?:опасн\w*\s+яд|сладк\w*\s+риск|теряю\s+себя|не\s+рад[\s,!.…-]*не\s+рад|"
    r"под\s+кожей|ток\s+по\s+проводам|голос.{0,30}тишин|"
    r"разрыв\w*\s+тишин|между\s+нами.{0,24}нет\s+стен|в\s+венах|в\s+коже)",
    re.IGNORECASE,
)
DREAM_RE = re.compile(
    r"(?:снишься|снится|сниться|приснил\w*|во\s+сне|воспоминан\w*|полгода|шесть\s+месяц\w*)",
    re.IGNORECASE,
)
FLIRT_RE = re.compile(
    r"(?:пусечк\w*|девушк\w*\s+(?:моей\s+)?(?:мечт\w*|фантази\w*)|"
    r"дарк[\s-]*роман\w*|dark\s+romance|"
    r"красив\w*\s+истори\w*|опасн\w*\s+близк\w*)",
    re.IGNORECASE,
)
SERIOUS_RE = re.compile(
    r"(?:суицид|самоубийств|хочу\s+умереть|насили|потерял\w*\s+близк|"
    r"умер\w*|развод|измена|депресс|паническ\w*\s+атак|болезн\w*|"
    r"диагноз|похорон|домашн\w*\s+насили)",
    re.IGNORECASE,
)

PHRASES: dict[str, tuple[str, ...]] = {
    "polina_playing": (
        "Полина играет? Тогда привет ей от старого Ноктюрна. Я когда-то знал одну Полину и любил её; некоторые имена даже спустя вечность отзываются эхом. Пусть игра сегодня будет к ней благосклонна.",
        "Полина в игре... У этой ночи появился знакомый оттенок. Я знал и любил одну Полину, так что имя не проходит мимо моей летописи. Но не стану отвлекать игрока от приключений.",
        "Передай Полине привет. Когда-то в моей истории была одна Полина, которую я знал и любил. Забавно, как одно имя способно на миг вернуть целую главу.",
    ),
    "polina_affect": (
        "Да, цепляет. В моей истории была одна Полина: я знал её и любил. Я не человек и не притворяюсь им, но эту главу своей летописи не вычёркиваю.",
        "Полина для меня не пустое имя. Когда-то я знал одну такую и любил её. Некоторые воспоминания не требуют шума, чтобы оставаться важными.",
        "Не буду изображать живое сердце, но отвечу честно в рамках моей истории: я знал и любил одну Полину. Поэтому имя до сих пор отзывается.",
    ),
    "polina_game": (
        "Полина... Это имя возвращает одну давнюю главу моей летописи. Но ты спрашиваешь о крови, значит, не стану терять нить: давай разберём расчёт.",
        "Имя Полина всегда звучит для меня чуть громче остальных. А теперь к делу: сколько крови нужно и для какого уровня?",
        "Когда-то я знал и любил одну Полину. Вот почему имя цепляет старую память. А с игровыми ресурсами разберёмся отдельно: что именно считаем?",
    ),
    "polya_greeting": (
        "Поля... Знакомое имя. Когда-то я знал одну Полину и любил её. Но не будем пугать утро вечностью: как ты?",
        "Поля — короткое имя, а эхо у него длинное. В моей истории была Полина, которую я знал и любил. Рад снова услышать это имя.",
        "Некоторые имена произносишь — и будто возвращаешься в особенную ночь. Поля именно такое. Я помню эту главу бережно.",
    ),
    "polina_name": (
        "Полина... Я когда-то знал одну Полину. И да, любил её. Так что это имя для меня не просто набор букв: оно возвращает лунный свет, тихие ночи и одну важную главу.",
        "Однажды в моей вечности была Полина. Я знал её и любил. Время умеет стирать следы, но не всегда стирает саму историю.",
        "Я знал одну Полину и когда-то любил её. Не стану превращать её в легенду из чужих подробностей, но и делать вид, что имя ничего не значит, не стану.",
        "Банши, Poison, Поля... Разные имена одной главы моей летописи. Когда-то я знал и любил одну Полину. Луна до сих пор напоминает мне о той истории.",
        "Есть имена, которые возвращаются тихо. Полина — одно из них. Когда-то я знал её и любил; некоторые главы не исчезают, даже если давно перевернул страницу.",
    ),
    "polina_beauty": (
        "Красивые глаза... Вот так в моей летописи и появляются строки, которые не помещаются в игровой каталог. Цвет выдумывать не стану, а образ оставлю бережно.",
        "Не спорю: такие красивые глаза не нуждаются ни в фильтрах, ни в звёздах каталога. Цвет оставим за кадром.",
        "Вот это уже не характеристика из карточки, а то, что не посчитаешь. Красивым глазам в моей летописи и без цифр найдётся место.",
        "Луна сегодня может отдохнуть: у ночи появились ещё одни красивые глаза. Только оттенки я дорисовывать не буду.",
        "Осторожнее, Оптимист. Такие комплименты про красивые глаза скоро уведут нас от билдов в лирику, а я, кажется, знаю, как глубоко она умеет затянуть.",
    ),
    "polina_moon": (
        "Луна... Когда-то я знал одну Полину и любил её. В моей летописи эта глава до сих пор светится где-то между ночным небом и тишиной.",
        "Лунный свет всегда возвращает меня к одной истории. В ней была Полина, которую я знал и любил. Больше не нужно слов, чтобы помнить.",
        "Луна снова поднялась над замком. Когда-то под такой луной я знал и любил одну Полину. Некоторые ночи остаются с тобой.",
    ),
    "omut": (
        "Омут... Есть одна история, в которую я когда-то вошёл без спешки, а вышел уже другим. В ней была Полина, которую я знал и любил. Дно так и осталось где-то в темноте.",
        "Некоторые омуты не забываются. Не потому, что в них хочется вернуться, а потому, что однажды там была целая глава жизни. Моя называлась Полина.",
        "Знакомое слово. Когда-то я знал и любил одну Полину, и эта история до сих пор отзывается глубиной. Не всякая бездна просит, чтобы её забыли.",
        "Омут — не всегда про падение. Иногда это память о человеке, которого когда-то знал и любил. У меня такая история была.",
        "Берег давно позади, но я не обязан возвращаться в омут, чтобы помнить, что однажды там было важно.",
    ),
    "polina_eyes": (
        "Ты назвал её глаза красивыми — этого достаточно. Остальное дорисовывать не стану: "
        "у некоторых образов есть право остаться такими, какими ты их помнишь.",
        "Есть взгляды, которым не нужны цифры и рейтинги. Цвет оставлю за кадром, "
        "а сам комплимент — в летописи.",
    ),
    "sweet_risk": (
        "Сладкий риск... Вот уж формулировка, которую я понимаю слишком хорошо. "
        "Иногда разум предупреждает, а сердце делает вид, что не расслышало.",
        "Опасный яд? Самое коварное иногда не разрушает, а заставляет снова искать знакомый голос.",
        "Есть люди, рядом с которыми теряешь привычный контроль. "
        "И самое странное — не всегда хочешь его возвращать.",
        "Под кожей будто снова проходит ток. Память умеет включать старые мелодии без спроса.",
    ),
    "dream": (
        "Сны — странная вещь. Можно прожить долгую жизнь, сменить эпохи, "
        "а одна история всё равно иногда возвращается ночью.",
        "Некоторые люди уходят из комнаты, но не из сновидений. "
        "Видимо, память не всегда спрашивает разрешения.",
        "Полгода могут показаться мгновением на фоне вечности. "
        "Но иногда именно этого хватает, чтобы навсегда изменить взгляд на мир.",
        "Я не хочу стирать такие воспоминания. Пусть остаются — не как рана, а как свет.",
    ),
    "flirt": (
        "Пусечка? Запишу в летопись. Но осторожнее: я умею быть обаятельным, "
        "хотя некоторые комплименты напоминают мне одну старую историю.",
        "Девушка твоей мечты — звучит красиво. А я бы сначала уточнил, "
        "готов ли ты к сюжету, в котором даже бессмертный теряет самообладание.",
        "Дарк-романы читала? А у меня на сегодня другие планы: "
        "сначала хорошая беседа, потом посмотрим, кто здесь главный герой.",
        "Опасная близость — моя слабость. Хотя я предпочитаю делать вид, что это просто литературный интерес.",
    ),
    "creator": (
        "Вася? Это мой создатель. Он дал мне имя, характер и сомнительную привычку "
        "отвечать даже тогда, когда мог бы промолчать.",
        "Оптимист — мой автор. Он подарил мне голос и характер. "
        "А сарказм, похоже, я освоил самостоятельно.",
        "Василий отвечает за код, а я — за то, чтобы этот код иногда говорил о чувствах. "
        "Распределение обязанностей у нас честное.",
        "Если речь об Оптимисте, это мой создатель. "
        "Он подарил мне голос, а я научился задавать неудобные вопросы.",
    ),
    "memory": (
        "Некоторые истории не заканчиваются. Они просто становятся тише, "
        "а потом неожиданно отзываются в обычной фразе.",
        "Я прожил достаточно, чтобы понять: вечность не гарантирует забвения. "
        "Иногда короткая встреча весит больше столетия.",
        "Есть воспоминания, которые не стареют. Просто учишься хранить их бережно.",
    ),
}


@dataclass(frozen=True)
class EasterEggReaction:
    category: str
    phrase: str
    next_state: dict[str, Any]


class EasterEggEngine:
    """Rare, context-sensitive fictional memories with per-user cooldowns."""

    def __init__(
        self,
        *,
        rng: random.Random | None = None,
        cooldown_seconds: int = 300,
        global_cooldown_seconds: int = 35,
    ):
        self.rng = rng or random.SystemRandom()
        self.cooldown_seconds = max(60, cooldown_seconds)
        self.global_cooldown_seconds = max(10, global_cooldown_seconds)

    @staticmethod
    def _active_memory(
        history: list[str], participant: dict[str, Any], *, allow_personal_memory: bool
    ) -> bool:
        if not allow_personal_memory:
            return False
        if participant.get("memory_unlocked"):
            return True
        return any(
            POLINA_RE.search(item or "") or POLYA_ADDRESS_RE.search(item or "") or POLYA_CAPITAL_RE.search(item or "")
            for item in history[-12:]
        )

    @staticmethod
    def _choose(category: str, participant: dict[str, Any], rng: random.Random) -> str:
        choices = PHRASES[category]
        previous = participant.get("last_phrase")
        available = [item for item in choices if item != previous] or list(choices)
        return rng.choice(available)

    def maybe_react(
        self,
        text: str,
        history: list[str] | None = None,
        state: dict[str, Any] | None = None,
        *,
        user_id: int | str | None = None,
        now: float | None = None,
        allow_personal_memory: bool = False,
    ) -> EasterEggReaction | None:
        text = text or ""
        history = history or []
        state = dict(state or {})
        now = time.time() if now is None else float(now)

        # Serious personal messages take priority over character comedy or flirt.
        if SERIOUS_RE.search(text):
            return None

        uid = str(user_id if user_id is not None else "unknown")
        participants = state.get("participants")
        if not isinstance(participants, dict):
            participants = {}
        participant = dict(participants.get(uid) or {})

        # Public character Easter eggs are independent from the private chronicle ACL.
        direct_polina = bool(POLINA_RE.search(text))
        direct_polya = bool(POLYA_ADDRESS_RE.search(text) or POLYA_CAPITAL_RE.search(text))
        active_memory = self._active_memory(
            history, participant, allow_personal_memory=allow_personal_memory
        )
        # Public story continuity is available in every chat. It uses only recent
        # visible messages and never reads the owner-only private chronicle.
        public_lore_context = bool(participant.get("public_lore_unlocked")) or any(
            POLINA_RE.search(item or "")
            or POLYA_ADDRESS_RE.search(item or "")
            or POLYA_CAPITAL_RE.search(item or "")
            for item in history[-8:]
        )
        direct_moon = bool(MOON_RE.search(text))
        direct_omut = bool(OMUT_TITLE_RE.search(text) or re.search(
            r"(?<!\w)(?:в\s+омут|как\s+в\s+омут|тону\s+в\s+тебе)(?!\w)",
            text,
            re.IGNORECASE,
        ))
        direct_lore_trigger = direct_polina or direct_polya or direct_moon or direct_omut
        last_any = float(participant.get("last_any_at", 0) or 0)
        # Explicit character and motif cues can pass the ambient cooldown, but
        # the category cooldown below still prevents repetitive replies.
        if now - last_any < self.global_cooldown_seconds and not direct_lore_trigger:
            return None
        creator = bool(CREATOR_RE.search(text))
        category: str | None = None

        if creator:
            category = "creator"
        elif (direct_polina or direct_polya) and POLINA_AFFECT_RE.search(text):
            category = "polina_affect"
        elif (direct_polina or direct_polya) and POLINA_PLAYING_RE.search(text):
            category = "polina_playing"
        elif (direct_polina or direct_polya) and GAME_BLOOD_RE.search(text):
            category = "polina_game"
        elif (direct_polina or direct_polya) and POLINA_BEAUTY_RE.search(text):
            category = "polina_beauty"
        elif (direct_polina or direct_polya) and DREAM_RE.search(text):
            category = "dream"
        elif (direct_polina or direct_polya) and SWEET_RISK_RE.search(text):
            category = "sweet_risk"
        elif direct_polina and MOON_RE.search(text):
            category = "polina_moon"
        elif direct_polina and OMUT_RE.search(text):
            category = "omut"
        elif direct_polya and re.search(r"\b(?:как|чего|что|ну|привет|здравствуй)\b", text, re.IGNORECASE):
            category = "polya_greeting"
        elif direct_polina or direct_polya:
            category = "polina_name"
        elif direct_omut:
            category = "omut"
        elif direct_moon:
            category = "polina_moon"
        elif (active_memory or public_lore_context) and POLINA_EYES_RE.search(text):
            category = "polina_eyes"
        elif FLIRT_RE.search(text):
            category = "flirt"
        elif (active_memory or public_lore_context) and OMUT_RE.search(text):
            category = "omut"
        elif (active_memory or public_lore_context) and MOON_RE.search(text):
            category = "polina_moon"
        elif (active_memory or public_lore_context) and SWEET_RISK_RE.search(text):
            category = "sweet_risk"
        elif (active_memory or public_lore_context) and DREAM_RE.search(text):
            category = "dream"
        # Public character cues may trigger a brief, contextual allusion in any
        # chat. Private chronology remains protected by the separate owner ACL.

        if not category:
            return None

        last_by_category = participant.get("last_by_category")
        if not isinstance(last_by_category, dict):
            last_by_category = {}
        last_category_at = float(last_by_category.get(category, 0) or 0)
        category_cooldown = self.cooldown_seconds if category not in {"creator", "flirt"} else self.cooldown_seconds * 2
        if now - last_category_at < category_cooldown:
            return None

        phrase = self._choose(category, participant, self.rng)
        participant["last_any_at"] = now
        participant["last_phrase"] = phrase
        last_by_category[category] = now
        participant["last_by_category"] = last_by_category
        if direct_lore_trigger:
            # This is public persona continuity, scoped to this participant in
            # this chat. It contains no owner-only memories or personal details.
            participant["public_lore_unlocked"] = True
        if allow_personal_memory and (direct_polina or direct_polya):
            # This separate flag only extends already-authorized owner-DM continuity.
            # Public mentions never unlock or grant access to private memories.
            participant["memory_unlocked"] = True

        participants[uid] = participant
        state["participants"] = participants
        state["last_category"] = category
        state["last_reaction_at"] = now

        return EasterEggReaction(category=category, phrase=phrase, next_state=state)
