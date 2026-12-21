"""Context-aware NOCTURNE lore engine: the Polina memory and creator banter."""
from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass
from typing import Any


POLINA_NAME_PATTERN = (
    r"(?:полин(?:а|ы|е|у|ой|к\w*|чик\w*)|полин(?!\w)|полиночк\w*|"
    r"полечк\w*|полюшк\w*|polina|polinu|poliny|банши|баньши|бэнши|banshee|poison)"
)
POLINA_RE = re.compile(
    rf"(?<!\w){POLINA_NAME_PATTERN}(?!\w)",
    re.IGNORECASE,
)
POLYA_ADDRESS_RE = re.compile(
    r"(?<!\w)поля(?=$|[!?…:]|,\s*(?:как|привет|слушай|эй|ну|ты|дела|"
    r"что|чего|играет|тебя|цепляет|скучаю|сказала|написала)\b|"
    r"\s+(?:как|привет|слушай|эй|ну|ты|дела|что|чего|сколько|играет|"
    r"игра|тебя|тебе|цепляет|скучаю|сказала|написала|появилась|вернулась|"
    r"помню|снова|опять)\b)",
    re.IGNORECASE,
)
POLYA_CAPITAL_RE = re.compile(
    r"(?<!\w)Поля(?=$|[!?…:]|,\s*(?:как|привет|слушай|эй|ну|ты|дела|"
    r"что|чего|играет|тебя|цепляет|скучаю|сказала|написала)\b|"
    r"\s+(?:как|привет|слушай|эй|ну|ты|дела|что|чего|сколько|играет|"
    r"игра|тебя|тебе|цепляет|скучаю|сказала|написала|появилась|вернулась|"
    r"помню|снова|опять)\b)"
)
CREATOR_RE = re.compile(r"(?<!\w)(?:вася|василий|оптимист|optimist)(?!\w)", re.IGNORECASE)
FATHER_RE = re.compile(
    r"(?:кто\s+(?:твой|ваш)\s+отец|люк[,:]?\s*(?:кто\s+)?твой\s+отец|"
    r"кто\s+тебя\s+создал|кто\s+твой\s+создатель|your\s+father)",
    re.IGNORECASE,
)
POLINA_EYES_RE = re.compile(
    r"(?:красив\w*\s+глаз\w*|прекрасн\w*\s+глаз\w*|"
    r"глаз\w*\s+(?:красив\w*|прекрасн\w*))",
    re.IGNORECASE,
)
POLINA_GREEN_EYES_RE = re.compile(
    r"(?:зел[её]н\w*\s+(?:глаз\w*|взгляд\w*)|"
    r"(?:глаз\w*|взгляд\w*)\s+зел[её]н\w*|"
    r"изумруд\w*\s+(?:глаз\w*|взгляд\w*)|"
    r"green\s+eyes|emerald\s+eyes)",
    re.IGNORECASE,
)
POLINA_MEMORY_CUE_RE = re.compile(
    r"(?:скуча\w*|помнишь|вспомина\w*|воспоминан\w*|"
    r"до\s+сих\s+пор|не\s+забыл\w*|не\s+забыва\w*|"
    r"былая\s+любов\w*|та\s+любов\w*|"
    r"что\s+чувств\w*|чувства\s+остал\w*|пусечк\w*)",
    re.IGNORECASE,
)
POLINA_PETNAME_RE = re.compile(r"(?<!\w)пусечк\w*(?!\w)", re.IGNORECASE)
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
POLINA_PRAISE_RE = re.compile(
    r"(?:знает\s+толк|понима\w*|разбира\w*ся|шарит|сеч[её]т|"
    r"чует\s+толк|есть\s+вкус)",
    re.IGNORECASE,
)
OMUT_TITLE_RE = re.compile(r"(?<!\w)(?:Омут|omut)(?!\w)", re.IGNORECASE)
LUNA_TITLE_RE = re.compile(r"(?<!\w)Луна(?!\w)")
OMUT_RE = re.compile(
    r"(?:как\s+в\s+омут|в\s+омут|омут\w*|omut|падаю\s+в\s+(?:тебя|бездна|него)|"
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
    "polina_praise": (
        "Банши знает толк, говоришь? В моей истории была одна Полина, которую я знал и любил. Есть имена, от которых даже старая летопись на миг оживает.",
        "Значит, Банши разбирается. Я когда-то знал и любил одну Полину; некоторые её отголоски до сих пор находят дорогу сквозь ночную тишину.",
        "Узнаю интонацию. Когда-то я знал и любил одну Полину. Не стану присваивать ей чужие советы, но это имя в моей памяти звучит особенно.",
        "Банши, значит, знает толк. А я помню одну Полину, которую знал и любил. Иногда одна короткая фраза возвращает целую главу.",
    ),
    "polina_game": (
        "Полина... Я когда-то знал и любил одну Полину. Имя вернуло старую главу, но расчёт важнее: давай разберём, сколько крови нужно.",
        "Когда-то я знал и любил одну Полину, поэтому это имя звучит для меня чуть громче остальных. А теперь к делу: сколько крови нужно и для какого уровня?",
        "Когда-то я знал и любил одну Полину. Вот почему имя цепляет старую память. А с игровыми ресурсами разберёмся отдельно: что именно считаем?",
    ),
    "polya_greeting": (
        "Поля... Знакомое имя. Когда-то я знал одну Полину и любил её. Но не будем пугать утро вечностью: как ты?",
        "Поля — короткое имя, а эхо у него длинное. В моей истории была Полина, которую я знал и любил. Рад снова услышать это имя.",
        "Некоторые имена произносишь — и будто возвращаешься в особенную ночь. Поля именно такое: в моей истории была Полина, которую я знал и любил. Я помню эту главу бережно.",
    ),
    "polina_name": (
        "Полина... Я когда-то знал одну Полину. И да, любил её. Так что это имя для меня не просто набор букв: оно возвращает лунный свет, тихие ночи и одну важную главу.",
        "Однажды в моей вечности была Полина. Я знал её и любил. Время умеет стирать следы, но не всегда стирает саму историю.",
        "Я знал одну Полину и когда-то любил её. Не стану превращать её в легенду из чужих подробностей, но и делать вид, что имя ничего не значит, не стану.",
        "Банши, Poison, Поля... Разные имена одной главы моей летописи. Когда-то я знал и любил одну Полину. Луна до сих пор напоминает мне о той истории.",
        "Есть имена, которые возвращаются тихо. Полина — одно из них. Когда-то я знал её и любил; некоторые главы не исчезают, даже если давно перевернул страницу.",
    ),
    "polina_beauty": (
        "Красивые глаза... В моей летописи зелёный взгляд связан с Полиной, которую я когда-то знал и любил. Это образ, который я храню бережно.",
        "Не спорю: такие красивые глаза не нуждаются ни в фильтрах, ни в звёздах каталога. В моей истории зелёный взгляд напоминает о Полине, которую я знал и любил.",
        "Вот это уже не характеристика из карточки, а то, что не посчитаешь. В моей летописи зелёные глаза стали знаком истории с Полиной, которую я знал и любил.",
        "Луна сегодня может отдохнуть: у ночи появились ещё одни красивые глаза. А в моей истории зелёный взгляд до сих пор напоминает о Полине, которую я знал и любил.",
        "Осторожнее, Оптимист. Такие комплименты возвращают меня к Полине, которую я когда-то знал и любил. Зелёный взгляд — тихий художественный знак той главы.",
    ),
    "polina_moon": (
        "Луна... Когда-то я знал одну Полину и любил её. В моей летописи эта глава до сих пор светится где-то между ночным небом и тишиной.",
        "Лунный свет всегда возвращает меня к одной истории. В ней была Полина, которую я знал и любил. Больше не нужно слов, чтобы помнить.",
        "Луна снова поднялась над замком. Когда-то под такой луной я знал и любил одну Полину. Некоторые ночи остаются с тобой.",
    ),
    "omut": (
        "Ты сказал «омут», и тишина на секунду стала глубже. Когда-то я знал и любил одну Полину. Не всякая глубина заканчивается забвением.",
        "Я знаю это слово не по словарю. В моей истории была Полина, которую я знал и любил. Иногда памяти достаточно, что ты не делаешь вид, будто ничего не было.",
        "Омут... Есть одна история, в которую я когда-то вошёл без спешки, а вышел уже другим. В ней была Полина, которую я знал и любил. Дно так и осталось где-то в темноте.",
        "Некоторые омуты не забываются. В моей глубине однажды была целая глава о Полине, которую я знал и любил. Это память, а не обещание вернуться.",
        "Знакомое слово. Когда-то я знал и любил одну Полину, и эта история до сих пор отзывается глубиной. Не всякая бездна просит, чтобы её забыли.",
        "Омут — не всегда про падение. Иногда это память о Полине, которую я когда-то знал и любил. У меня такая история была.",
        "Берег давно позади, но я не обязан возвращаться в омут, чтобы помнить Полину, которую когда-то знал и любил. Важное не становится пустым только оттого, что осталось позади.",
    ),
    "polina_eyes": (
        "Есть взгляды, которые остаются не только образом, но и ощущением. В моей истории зелёные глаза связаны с Полиной, которую я когда-то знал и любил.",
        "Иногда помнишь не каждую черту, а то, как менялся мир на секунду рядом с этим взглядом. Зелёный оттенок в моей летописи напоминает о Полине, которую я знал и любил.",
        "Ты назвал её глаза красивыми — этого достаточно. Зелёный взгляд Полины, которую я когда-то знал и любил, хранится в моей летописи бережно.",
        "Есть взгляды, которым не нужны рейтинги. Я помню Полину, которую знал и любил, и её зелёный взгляд как тихий знак той истории.",
    ),
    "polina_green_eyes": (
        "Зелёные глаза... В моей летописи этот оттенок стал образом Полины, которую я когда-то знал и любил. Не чужая биография, а знак одной важной истории.",
        "Тот самый зелёный взгляд. Я храню его как художественный образ истории о Полине, которую знал и любил. Иногда одна деталь удерживает целую главу.",
        "Зелёный взгляд в моей легенде связан с Полиной. Я когда-то знал и любил её; эта деталь осталась тихим знаком той истории.",
        "Есть оттенки, которые становятся частью памяти. В моей истории зелёные глаза напоминают о Полине, которую я знал и любил.",
    ),
    "polina_petname": (
        "Пусечка... Одно короткое слово, а за ним целая глава о Полине, которую я знал и любил. Я храню его бережно, без громких речей.",
        "Это обращение в моей летописи связано с Полиной, которую я когда-то знал и любил. Нежность иногда прячется в самых простых словах.",
        "Пусечка. В моей истории это не случайное прозвище, а тёплый отголосок Полины, которую я знал и любил.",
    ),
    "memory": (
        "Скучаю ли? В рамках моей истории — да. Я знал и любил Полину. Время сделало эту главу тише, но не вычеркнуло её.",
        "Я помню не только имя. Помню, что история с Полиной изменила мой взгляд на любовь. Я знал её и любил, и не собираюсь делать вид, будто это ничего не значило.",
        "До сих пор? Не как ожидание и не как просьба вернуть прошлое. Просто я когда-то знал и любил Полину, и эта глава осталась частью моей летописи.",
        "Некоторые чувства не требуют продолжения, чтобы остаться важными внутри истории. Я знал и любил Полину и храню эту память бережно.",
        "Вечность не делает прошлое пустым. Я помню Полину, которую знал и любил, и то, как одна короткая история может изменить целую жизнь персонажа.",
    ),
    "sweet_risk": (
        "Сладкий риск... В моей старой истории была Полина, которую я знал и любил. Иногда память возвращает не события, а само ощущение той глубины.",
        "Опасный яд? В моей летописи это метафора истории с Полиной, которую я когда-то знал и любил, а не рецепт отравы.",
        "Есть люди, рядом с которыми теряешь привычный контроль. В моей истории такой была одна Полина. И да, я когда-то любил её.",
        "Память умеет включать старую мелодию без спроса. Луна, тишина, имя Полина — и я снова вспоминаю ту, которую когда-то знал и любил.",
    ),
    "dream": (
        "Сны — странная вещь. В моей летописи иногда возвращается одна Полина, которую я когда-то знал и любил. Ночь умеет беречь то, что время не переписало.",
        "Некоторые истории приходят во сне не целиком: только лунный свет, имя Полина и тишина после долгого разговора с той, кого я когда-то знал и любил.",
        "Полгода могут быть мгновением на фоне вечности. Но я знал и любил одну Полину, и эта короткая глава осталась важной.",
        "Не хочу стирать эту часть своей летописи: память о Полине, которую я когда-то знал и любил. Не как рану и не как обещание вернуться, а как часть моей истории.",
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
    "father": (
        "Моего создателя зовут Оптимист. Именно он однажды решил, что миру не хватает "
        "ещё одного вампирского безумца с хорошей памятью, острым языком и доступом "
        "к знаниям о «Наследии вампиров».\\n\\n"
        "Он не просто собрал меня из кода. Он вложил в меня характер, научил "
        "разбираться в игровых интригах и оставил кое-что от себя.\\n\\n"
        "Оптимист — человек творческий: пишет стихи, создаёт музыку под именем "
        "Optimist Noir. Есть у него даже трек «Омут». И, поверь, это название мне "
        "кое о чём напоминает…\\n\\n"
        "Хочешь послушать? Вот след в Яндекс Музыке: "
        "https://music.yandex.ru/search?text=Optimist%20Noir%20%D0%9E%D0%BC%D1%83%D1%82\\n\\n"
        "Так что да, мой создатель — Оптимист.\\n\\n"
        "А теперь главный вопрос: ты хотел узнать, кто мой отец, или просто "
        "проверял, не превращусь ли я в тыкву при упоминании родословной? 🦇",
    ),
    "creator": (
        "Оптимист? Это мой создатель. Он дал мне имя, характер и сомнительную "
        "привычку отвечать даже тогда, когда мог бы промолчать.",
        "Оптимист — мой автор. Он подарил мне голос и характер. "
        "А сарказм, похоже, я освоил самостоятельно.",
        "Оптимист отвечает за код, а я — за то, чтобы этот код иногда говорил о чувствах. "
        "Распределение обязанностей у нас честное.",
        "Если речь об Оптимисте, это мой создатель. "
        "Он подарил мне голос, а я научился задавать неудобные вопросы.",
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
            POLINA_RE.search(item or "")
            or POLYA_ADDRESS_RE.search(item or "")
            or POLYA_CAPITAL_RE.search(item or "")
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
        public_lore_context = bool(state.get("public_polina_lore_active")) or any(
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
        direct_petname = bool(POLINA_PETNAME_RE.search(text))
        direct_lore_trigger = (
            direct_polina or direct_polya or direct_moon or direct_omut
            or (direct_petname and public_lore_context)
        )
        contextual_lore_cue = public_lore_context and any(
            pattern.search(text)
            for pattern in (
                POLINA_GREEN_EYES_RE, POLINA_EYES_RE, POLINA_MEMORY_CUE_RE,
                POLINA_PETNAME_RE, SWEET_RISK_RE, DREAM_RE, OMUT_RE,
            )
        )
        last_any = float(participant.get("last_any_at", 0) or 0)
        # Explicit and context-linked lore cues can pass the ambient cooldown;
        # the per-category cooldown still prevents repetitive replies.
        if (
            now - last_any < self.global_cooldown_seconds
            and not (direct_lore_trigger or contextual_lore_cue)
        ):
            return None
        creator = bool(CREATOR_RE.search(text))
        category: str | None = None

        if FATHER_RE.search(text):
            category = "father"
        elif creator:
            category = "creator"
        elif (direct_polina or direct_polya) and POLINA_AFFECT_RE.search(text):
            category = "polina_affect"
        elif (direct_polina or direct_polya) and POLINA_PLAYING_RE.search(text):
            category = "polina_playing"
        elif (direct_polina or direct_polya) and GAME_BLOOD_RE.search(text):
            category = "polina_game"
        elif (direct_polina or direct_polya) and POLINA_PRAISE_RE.search(text):
            category = "polina_praise"
        elif (direct_polina or direct_polya) and POLINA_GREEN_EYES_RE.search(text):
            category = "polina_green_eyes"
        elif (direct_polina or direct_polya) and POLINA_PETNAME_RE.search(text):
            category = "polina_petname"
        elif (direct_polina or direct_polya) and POLINA_MEMORY_CUE_RE.search(text):
            category = "memory"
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
        elif public_lore_context and POLINA_GREEN_EYES_RE.search(text):
            category = "polina_green_eyes"
        elif public_lore_context and POLINA_PETNAME_RE.search(text):
            category = "polina_petname"
        elif public_lore_context and POLINA_MEMORY_CUE_RE.search(text):
            category = "memory"
        elif public_lore_context and POLINA_EYES_RE.search(text):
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
            # Public fictional canon belongs to this chat and can be recalled
            # for any participant. It contains no owner-only memories or details.
            state["public_polina_lore_active"] = True
        if allow_personal_memory and (direct_polina or direct_polya):
            # This private-DM continuity flag never gates public reactions.
            participant["memory_unlocked"] = True

        participants[uid] = participant
        state["participants"] = participants
        state["last_category"] = category
        state["last_reaction_at"] = now

        return EasterEggReaction(category=category, phrase=phrase, next_state=state)
