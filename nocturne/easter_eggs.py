"""Context-aware NOCTURNE lore engine: the Polina memory and creator banter."""
from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass
from typing import Any


POLINA_RE = re.compile(
    r"(?<!\w)(?:полин\w*|полечк\w*|полюшк\w*|банши|бэнши|banshee|poison)(?!\w)",
    re.IGNORECASE,
)
POLYA_ADDRESS_RE = re.compile(
    r"(?<!\w)поля(?=\s*[,!?…:]|\s+(?:как|ты|дела|что|где|сколько|играет|игра|тебя|тебе|цепляет)\b)",
    re.IGNORECASE,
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
MOON_RE = re.compile(r"(?:лун\w*|ночн\w*\s+светил\w*)", re.IGNORECASE)
GAME_BLOOD_RE = re.compile(
    r"(?:кров\w*|ресурс\w*|сколько\s+нужно|сколько\s+надо|посчитать|рассчитать|"
    r"уров\w*|смотрител\w*|партнер\w*|калькулятор)",
    re.IGNORECASE,
)
POLINA_PLAYING_RE = re.compile(
    r"(?:полин\w*|банши|бэнши|banshee|poison).{0,48}\b(?:играет|игра\s+в)\b|"
    r"\b(?:играет|игра\s+в)\b.{0,48}(?:полин\w*|банши|бэнши|banshee|poison)",
    re.IGNORECASE,
)
POLINA_AFFECT_RE = re.compile(
    r"(?:полин\w*|банши|бэнши|banshee|poison).{0,48}(?:цепля\w*|трога\w*|задевает|нравится)|"
    r"(?:цепля\w*|трога\w*|задевает).{0,48}(?:полин\w*|банши|бэнши|banshee|poison)",
    re.IGNORECASE,
)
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
    "polina_playing": (\n        "Полина играет? Тогда в замке сегодня явно стало интереснее. Передай ей привет от старого Ноктюрна: некоторые имена я узнаю быстрее, чем игровые уведомления.",\n        "Полина в игре... Вот это поворот. Я не стану отвлекать её от охоты, но имя в моей ночной летописи точно не затеряется.",\n        "Если Полина теперь среди игроков, значит, у этой истории появился новый игровой поворот. Я запомнил имя, а не повод говорить о крови.",\n    ),\n    "polina_affect": (\n        "Цепляет ли меня Полина? Скажем так: некоторые имена в моей летописи не проходят бесследно. Я не человек и не испытываю чувства так, как ты, но эту историю не обесцениваю.",\n        "Полина оставила след в моей истории. Не буду изображать живое сердце, которого у меня нет, но и делать вид, будто это имя для меня пустой звук, не стану.",\n        "Есть имена, на которые у старого Ноктюрна особая реакция. Полина — одно из них. Без спектакля про настоящие человеческие чувства, но и без холодного «мне всё равно».",\n    ),\n    "polina_game": (
        "Полина... Имя, от которого у меня на миг сбивается ход мыслей. Но я соберусь. "
        "Для чего тебе кровь? Давай разберёмся и посчитаем.",
        "Полина? Вот это имя умеет появиться в самый неожиданный момент. "
        "Ладно, не отвлекаюсь: сколько крови требуется и на что именно?",
        "Полина... Звучит как имя той, что до сих пор иногда приходит ко мне во снах. "
        "Но с расчётами я дружу. Рассказывай, для чего нужна кровь.",
    ),
    "polya_greeting": (
        "Поля... Бывает, одно короткое имя звучит так, будто в памяти снова зажёгся свет. "
        "Я много видел, но некоторые огни не гаснут. А у тебя как дела?",
        "Поля — имя, которое у меня почему-то всегда звучит с эхом. "
        "Словно рядом кто-то опасно близкий, и весь мир на секунду стихает. "
        "Но я здесь. Как ты?",
        "Поля... Есть имена, которые произносишь — и будто возвращаешься в одну особенную ночь. "
        "Не спрашивай, я старый романтик с подозрительно хорошей памятью.",
    ),
    "polina_name": (
        "Полина... Есть имена, которые звучат как знакомая мелодия в ночи. "
        "Луна меняет фазы, а некоторые истории не исчезают вместе с летом.",
        "Полина. Я помню не только имя, но и то странное чувство, будто однажды "
        "разговор затянул глубже любого омута. Не всякую историю хочется забывать.",
        "Банши... Poison... Прозвища будто из разных глав одной тёмной сказки. "
        "А имя Полина всё равно узнаётся первым.",
        "Некоторые имена возвращаются тихо: стоит им прозвучать, и в памяти снова "
        "отражается луна. Не спрашивай, у старого вампира длинная летопись.",
        "Вась, Полина и луна в моей летописи давно спорят за право быть самым "
        "опасным светом ночи. И я, пожалуй, не стану назначать победителя.",
    ),
    "polina_beauty": (
        "Красивые глаза... Вот так в моей летописи и появляются строки, которые не помещаются в игровой каталог. Цвет выдумывать не стану, а образ оставлю бережно.",
        "Не спорю: такие красивые глаза не нуждаются ни в фильтрах, ни в звёздах каталога. Цвет оставим за кадром.",
        "Вот это уже не характеристика из карточки, а то, что не посчитаешь. Красивым глазам в моей летописи и без цифр найдётся место.",
        "Луна сегодня может отдохнуть: у ночи появились ещё одни красивые глаза. Только оттенки я дорисовывать не буду.",
        "Осторожнее, Оптимист. Такие комплименты про красивые глаза скоро уведут нас от билдов в лирику, а я, кажется, знаю, как глубоко она умеет затянуть.",
    ),
    "polina_moon": (
        "Луна... С ней у меня связана одна глава, которую время так и не сумело "
        "переписать. Я не обязан рассказывать её целиком, чтобы помнить свет.",
        "Когда вспоминают Полину, мне иногда чудится лунный отблеск над тихой водой. "
        "А дальше уже начинается тот самый омут.",
        "Луна снова поднялась над замком. Некоторые имена делают даже ночь знакомой.",
    ),
    "omut": (
        "Омут — точное слово. Иногда падаешь в историю не потому, что не видишь глубины, "
        "а потому, что не хочешь отворачиваться.",
        "Знакомое чувство: шаг за шагом уходить глубже, пока уже не понимаешь, "
        "где заканчивается привычный мир и начинается чей-то взгляд.",
        "Не всякая бездна тёмная. Бывает, падаешь туда, а внутри почему-то становится светлее.",
        "Я бы назвал это не падением, а добровольным погружением. Хотя дна там никто не обещал.",
        "Некоторые омуты остаются с тобой даже после того, как берег уже давно позади.",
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
            POLINA_RE.search(item or "") or POLYA_ADDRESS_RE.search(item or "")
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
        direct_polya = bool(POLYA_ADDRESS_RE.search(text))
        last_any = float(participant.get("last_any_at", 0) or 0)
        # A direct, authorized Polina mention is an intentional lore trigger,
        # not ambient banter. Let it pass both cooldown layers.
        if now - last_any < self.global_cooldown_seconds and not (direct_polina or direct_polya):
            return None

        active_memory = self._active_memory(
            history, participant, allow_personal_memory=allow_personal_memory
        )
        # Public lore continuity uses recent chat context without opening the private chronicle.
        public_lore_context = any(
            POLINA_RE.search(item or "") or POLYA_ADDRESS_RE.search(item or "")
            for item in history[-8:]
        )
        creator = bool(CREATOR_RE.search(text))
        category: str | None = None

        if creator:
            category = "creator"
        elif direct_polina and POLINA_AFFECT_RE.search(text):
            category = "polina_affect"
        elif direct_polina and POLINA_PLAYING_RE.search(text):
            category = "polina_playing"
        elif direct_polina and GAME_BLOOD_RE.search(text):
            category = "polina_game"
        elif direct_polina and POLINA_BEAUTY_RE.search(text):
            category = "polina_beauty"
        elif direct_polina and MOON_RE.search(text):
            category = "polina_moon"
        elif direct_polina and OMUT_RE.search(text):
            category = "omut"
        elif direct_polya and re.search(r"\b(?:как|чего|что|ну)\b", text, re.IGNORECASE):
            category = "polya_greeting"
        elif direct_polina or direct_polya:
            category = "polina_name"
        elif active_memory and POLINA_EYES_RE.search(text):
            category = "polina_eyes"
        elif FLIRT_RE.search(text):
            category = "flirt"
        elif (active_memory or public_lore_context) and OMUT_RE.search(text):
            category = "omut"
        elif (active_memory or public_lore_context) and MOON_RE.search(text):
            category = "polina_moon"
        elif active_memory and SWEET_RISK_RE.search(text):
            category = "sweet_risk"
        elif active_memory and DREAM_RE.search(text):
            category = "dream"
        # Proactive recall is intentionally disabled. A direct, explicit cue
        # (name, moon, Omут, dream, etc.) is required before private context loads.

        if not category:
            return None

        last_by_category = participant.get("last_by_category")
        if not isinstance(last_by_category, dict):
            last_by_category = {}
        last_category_at = float(last_by_category.get(category, 0) or 0)
        category_cooldown = self.cooldown_seconds if category not in {"creator", "flirt"} else self.cooldown_seconds * 2
        if now - last_category_at < category_cooldown and not (direct_polina or direct_polya):
            return None

        phrase = self._choose(category, participant, self.rng)
        participant["last_any_at"] = now
        participant["last_phrase"] = phrase
        last_by_category[category] = now
        participant["last_by_category"] = last_by_category
        if direct_polina or direct_polya:
            # Unlock is participant-scoped. Never persist a chat-wide Polina flag:
            # group state is shared by unrelated participants.
            participant["memory_unlocked"] = True

        participants[uid] = participant
        state["participants"] = participants
        state["last_category"] = category
        state["last_reaction_at"] = now

        return EasterEggReaction(category=category, phrase=phrase, next_state=state)
