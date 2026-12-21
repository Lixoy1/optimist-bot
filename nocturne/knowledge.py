"""Game data loader, character cards and local guide retrieval."""
from __future__ import annotations

import base64
import gzip
import html
import io
import json
import logging
import re
import tempfile
from urllib.parse import quote, urlparse
from collections import Counter
from pathlib import Path
from typing import Any

import aiohttp
from PIL import Image, UnidentifiedImageError

from .store import SQLiteStore
from .game_domains import (
    detect_game_domains, resolve_game_domains, document_matches_domain,
    domain_retrieval_terms, extract_domain_sections, fact_matches_domain,
)

log = logging.getLogger(__name__)

GUIDE_EXCLUDED_DIRECTORY_NAMES = frozenset({
    ".git",
    ".local-backups",
    "backup",
    "backups",
    "draft",
    "drafts",
    "export",
    "exports",
    "personal",
    "personal-notes",
    "personal_notes",
    "private",
    "private-notes",
    "private_notes",
    "temp",
    "temporary",
    "tmp",
    "telegram-exports",
    "telegram_exports",
    "user-private",
    "user_private",
})
GUIDE_PRIVATE_FILENAME_RE = re.compile(
    r"(?:^|[_-])(?:personal|private|chat[_-]?history|chat[_-]?export|"
    r"conversation[_-]?export|telegram[_-]?export)(?:[_-]|$)",
    re.IGNORECASE,
)

def _guide_frontmatter_is_private(body: str) -> bool:
    stripped = (body or "").lstrip()
    if not stripped.startswith("---"):
        return False
    parts = stripped.split("---", 2)
    if len(parts) < 3:
        return False
    for line in parts[1].splitlines():
        key, separator, value = line.partition(":")
        if not separator:
            continue
        key = key.strip().casefold()
        value = value.split("#", 1)[0].strip().strip("\"'").casefold()
        if key in {"nocturne_index", "index_for_nocturne"} and value in {
            "false", "no", "off", "0"
        }:
            return True
        if key in {"visibility", "audience", "privacy"} and value in {
            "private", "personal", "owner-only", "owner_only"
        }:
            return True
    return False


ATTRIBUTE_NAMES = {
    "strength": "Сила",
    "allure": "Харизма",
    "intellect": "Интеллект",
    "spirit": "Воля",
}

ITEM_CATEGORY_NAMES = {
    "book": "Книги",
    "talent": "Свитки и материалы талантов",
    "coins": "Жетоны и прочие расходники",
    "guild_exp": "Материалы гильдии",
    "clothes": "Одежда",
    "intimacy": "Близость",
    "attraction": "Влечение",
    "skin": "Карточки обликов",
    "league": "Лига",
}
ITEM_TAG_NAMES = {
    "for_warden": "для Смотрителей",
    "random": "случайный атрибут",
    "talent_exp": "опыт талантов",
    "talent_attribute": "рукопись атрибута",
    "talent_stars": "звёздность таланта",
    "strength": "Сила",
    "allure": "Харизма",
    "intellect": "Интеллект",
    "spirit": "Воля",
    "for_guild": "для гильдии",
    "donation_award": "вклад гильдии",
    "capital_bucket": "капитал",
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
    # Common Russian Guild shorthand used in player chat.
    (r"\bги(?:[- ]?(?:чат\w*|магаз\w*|монет\w*))?\b",
     "ги гильдия гильдии гильдейский гильдейская гильдейские соги согильдийцы согильдиец чат гильдии магазин гильдии guild guilds guild chat guild store guild coins guild members"),
    (r"\bсоги\b|\bсогильди\w*",
     "соги согильдийцы согильдиец участники гильдии guild members guildmates"),
    (r"\b(?:роw|р[оo]в)\b|guild\s*vs\s*guild|rite\s+of\s+war",
     "роу ров роw рoв гвг гильдейская война rite of war guild versus guild guild battle towers watchtowers захват башни защита башни"),
    (r"\b(калькулятор\w*|репутаци\w*|симуляци\w*|расчет\w*|расчёт\w*)",
     "калькулятор репутация reputation simulation симуляция прогноз ручной автоматический прогноз распределение ресурсов смотрители талант опыт exp calculator manual forecast selected wardens") ,
    (r"\b(нович\w*|начинающ\w*|развити\w* аккаунт\w*|прогресс\w* аккаунт\w*)",
     "новичок новичкам начало старт развитие аккаунта прогресс приоритеты основной состав вложения ресурсы beginner beginner guide account progression new player start priorities main team investment resources"),
    (r"\b(куда вкладыва\w*|распредел\w* ресурс\w*|копить ресурс\w*|эконом\w* ресурс\w*)",
     "куда вкладывать распределение ресурсов накопление запас траты приоритеты развитие resource allocation investment stockpile saving spending priorities progression"),
    (r"\bгосподств\w*|\bdominance\b",
     "господство господства господстве господством лорд защитник профиль атрибуты сила харизма интеллект воля замок ресурсы летучие мыши исследование развитие показатели dominance lord protector profile attributes total strength allure intellect spirit castle resources bats exploration attribute"),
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
    (r"\b(смотрител\w*|warden\w*)",
     "смотритель смотрители смотрителя смотрителей талант таланты звезды специализация развитие прокачка warden wardens talent talents stars specialization development"),
    (r"\b(партнер\w*|партн[её]р\w*|возлюблен\w*|lover\w*)",
     "партнер партнеры возлюбленный возлюбленные близость влечение доверие свидание романтика наследник кровные узы lover lovers intimacy attraction affinity date romance heir scarlet bonds"),
    (r"\b(рыбалк\w*|fishing|dark lake)\b",
     "рыбалка рыбалки рыбалке улов поклёвка поклевка вытягивание храм тёмного озера монеты сундук свитки dark lake fishing fish catch waterlogged treasure aterrimus coins temple"),
    (r"\b(ги[-\s]?чат\w*|ги|гв|соги|гильдчат)\b|гильди\w*|согильди\w*|rite of war|bloodtide",
     "гильдия гильдии гильдейский согильдийцы согильдиец чат гильдчат гв башни захват роли гильдейские монеты пожертвования богатство guild guildmaster officer veteran guild chat rite of war bloodtide donations guild wealth"),
    (r"\b(ресы|фарм\w*|дейлик\w*|сейв\w*|слив\w*|залив\w*|дроп\w*|пачк\w*|сетап\w*|керри)\b",
     "ресурсы фармить ежедневные задания копить сохранять тратить расход награды случайный лут боевой состав конфигурация главный боец resource farm daily tasks stockpile spending rewards loot roster build carry"),
    (r"\b(свиток\w*|свитки|скрипт\w*|рукопис\w*)\b",
     "талантный свиток прямой свиток свиток опыта талантов рукопись шанс talent scroll talent exp scroll script manuscript direct scroll"),
    (r"\b(арен\w*|arena\b)",
     "арена атакующий ростер флаги вызов реванш охота тренажерный зал arena roster flags challenge revenge hunt gym"),
    (r"\b(фамильяр\w*|питом\w*|familiar\w*)",
     "фамильяр фамильяры питомец питомцы гнездо яйцо конъюнкция мутация наследование связь familiar familiars nest egg conjunction mutation inheritance bond"),
    (r"\b(конклав\w*|conclave\w*)",
     "конклав совет советы баллы совета флаги печати дерево ветви книги атрибуты conclave assembly points seals tree"),
    (r"\b(нектар\w*|кров\w*|летуч\w*\s+мыш\w*|nectar\b|bats\b)",
     "нектар кровь летучие мыши сбор замок ресурсы расход атрибуты харизма интеллект воля nectar blood bats castle collection resources allure intellect spirit"),
    (r"\b(исследован\w*|exploration\b)",
     "исследование главы этапы летучие мыши сила основной квест exploration chapters bats strength main quest"),
    (r"\b(событи\w*|ивент\w*|event\w*|рейтинг\w*|ranking\w*)",
     "событие ивент рейтинг очки награды расписание подготовка накопления event events ranking ranks rewards schedule preparation stockpile"),
)

WIKI_QUERY_EXPANSIONS = (
    (r"\bгосподств\w*|\bdominance\b",
     "господство господства господстве господством лорд защитник профиль атрибуты сила харизма интеллект воля замок ресурсы летучие мыши исследование развитие показатели dominance lord protector profile attributes total strength allure intellect spirit castle resources bats exploration attribute"),
    (r"\bбанкет\w*|\bbanquet\w*|\bпир\w*",
     "банкет банкеты банкетный пиры магазин очки участия обновление награды banquet banquets banquet store banquet points banquet entries banquet participation banquet refresh"),
    (r"\bрейтинг\w*|\bранг\w*|\bтоп\w*|\bleaderboard\w*|\branking\w*",
     "рейтинг рейтинги ранги таблица лидеров личный гильдейский очки баллы соревнование событие ranking rankings leaderboard ranked event personal guild mvp score points"),
    (r"\bивент\w*|\bсобыти\w*|\bevent\w*|\bminigame\w*",
     "event events event_type event_mechanics minigame seasonal cross-server schedule reward rewards ивенты события миниигра"),
    (r"\bнаград\w*|\bприз\w*|\breward\w*|\bprize\w*",
     "reward rewards prize prizes reward_types ranking_reward progress_rewards награды призы магазин"),
    (r"\bмагазин\w*|\bstore\w*|\bshop\w*",
     "store stores shop shop_stock inventory refresh banquet_store event_store магазин магазины ассортимент обновление"),
    (r"\bсмотрител\w*|\bwarden\w*",
     "смотритель смотрители смотрителя смотрителей таланты звезды специализация развитие прокачка warden wardens talents stars specialization development"),
    (r"\bпартнер\w*|\bпартн[её]р\w*|\bвозлюблен\w*|\blover\w*",
     "партнер партнеры возлюбленный возлюбленные близость влечение доверие свидание романтика наследник кровные узы lover lovers intimacy attraction affinity date romance heir scarlet bonds"),
    (r"\bсила\w*|\bхаризм\w*|\bинтеллект\w*|\bвол\w*|\bstrength\b|\ballure\b|\bintellect\b|\bspirit\b",
     "сила харизма интеллект воля атрибут характеристика нектар кровь летучие мыши исследование арена power strength allure intellect spirit attribute"),
    (r"\bвдохновен\w*|\binspiration\b",
     "вдохновение дикая охота монстры нуара рудра вотан артемида финн эдди scarlet sam grendel inspiration wild hunt noir monsters"),
    (r"\bконклав\w*|\bconclave\w*|\bпеча\w*",
     "конклав совет советы баллы совета флаги печати дерево ветви книги атрибуты conclave assembly points seals tree"),
    (r"\bарен\w*|\barena\b",
     "арена атакующий ростер смотрители флаги вызов реванш охота тренажерный зал arena challenge revenge hunt roster"),
    (r"\bфамильяр\w*|\bпитом\w*|\bfamiliar\w*",
     "фамильяры питомцы яйцо скрещивание мутация наследование связь вольер бонды familiar egg conjunction mutation inheritance bond"),
    (r"\bисследован\w*|\bexploration\b",
     "исследование главы этапы летучие мыши сила основной квест exploration chapters bats strength main quest"),
    (r"\bнектар\w*|\bbats\b|\bлетуч\w*\s+мыш\w*|\bкровь\b",
     "нектар летучие мыши кровь харизма интеллект воля сбор замок ресурсы расход nectar bats blood allure intellect spirit castle collection"),
)

WIKI_EVENT_INTENT_RE = re.compile(
    r"(событи|ивент|event|minigame|календар|расписан|предстоящ|банкет|banquet)",
    re.IGNORECASE,
)
WIKI_RANKING_INTENT_RE = re.compile(
    r"(рейтинг|ранг|топ|leaderboard|ranking|ranked)", re.IGNORECASE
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
    "fishing": (
        "рыбалка поклёвка улов Смотрители Сила Power сундук свитки монеты Тёмного озера "
        "fishing Dark Lake Temple Waterlogged Treasure coins Aterrimus"
    ),
    "guild": (
        "гильдия гильдии гильдейский гильдейская соги согильдийцы гильдейский чат "
        "гильдейский магазин гильдейские монеты вклад пожертвование "
        "guild guilds guild chat guild store guild coins guild members guildmaster officer "
        "rite of war guild versus guild watchtowers"
    ),
    "rite_of_war": (
        "Война гильдий Rite of War RoW две команды по пять Смотрителей Dominance "
        "карта башни аванпосты Watchtowers Outposts Fortress Citadel Stamina "
        "Dominator Sentinel Striker Reaper Warrior Guildmaster Officers"
    ),
    "bloodtide": (
        "Кровавый прилив Bloodtide Power удар Смотрителя монстр карта награды гильдии"
    ),
    "league": (
        "Лига Смотрителей Warden League атрибут конкурс заявка Talent EXP Престиж"
    ),
    "arena": (
        "арена арене арены атакующий атакующие атака нападение вызовы реванш "
        "состав связка ростер пачка смотрители атрибуты навыки баффы флаги power "
        "arena attack attacker roster team challenge random direct revenge hunt "
        "arena skills arena buffs flags"
    ),
    "underworld": (
        "Нижний мир Underworld области узлы вылазка Смотрители Партнёр помощник"
    ),
    "cursed_ruins": (
        "Проклятые руины Cursed Ruins клетки этажи лестница выход сундуки летучие мыши "
        "маршрут бюджет стоимость награда стратегия"
    ),
    "web_of_shadows": (
        "Паутина теней Web of Shadows отправка диспетчеризация Смотрители таланты атрибуты "
        "Strength Allure Intellect Spirit Auto Dispatch ресурс"
    ),
    "sinistria": (
        "Синистрия Sinistria Ковен Коалиция Journey Путь межсерверная война карта мосты "
        "Citadel Infirmary Ledger Altar"
    ),
    "treasury": (
        "Сокровищница Музей Treasury System артефакты экспонаты витрины наборы "
        "испытания благословения очки коллекции"
    ),
    "nightwings_race": (
        "Гонка Ночных Крыльев Nightwings Race Nectar Guild Energy Stamina пожертвования "
        "фазы очки личный рейтинг рейтинг гильдии"
    ),
    "strategy": (
        "прогресс развитие аккаунта новичок приоритеты вложения распределение ресурсов "
        "основной состав долгосрочная прокачка progression account beginner priorities "
        "investment resource allocation main team development strategy"
    ),
    "pet": (
        "питомцы фамильяры эволюция мутация яйцо скрещивание наследование выводить "
        "вольер familiar familiars pets evolution mutation egg breeding inheritance"
    ),
    "economy": (
        "ресурсы кровь нектар летучие мыши запас накопление траты расход экономика "
        "resource economy blood nectar bats stockpile saving spending"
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
        self._wiki_manifest: dict[str, Any] = {}
        self._wiki_sources: dict[str, dict[str, Any]] = {}
        self._wiki_entities: list[dict[str, Any]] = []
        self._wiki_entity_by_id: dict[str, dict[str, Any]] = {}
        self._wiki_facts: list[dict[str, Any]] = []
        self._wiki_relations: list[dict[str, Any]] = []
        self._load_wiki_package()
        self._asset_cache.mkdir(parents=True, exist_ok=True)

    def _load_wiki_package(self) -> None:
        """Load the versioned Wiki snapshot directly, without touching SQLite/Core v2."""
        package_dir = self.data_dir / "knowledge_base"
        if not package_dir.is_dir():
            return

        def read_items(filename: str) -> list[dict[str, Any]]:
            path = package_dir / filename
            if not path.exists():
                return []
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                log.warning("Could not load NOCTURNE Wiki package file: %s", path)
                return []
            items = payload.get("items", []) if isinstance(payload, dict) else []
            return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []

        try:
            manifest_path = package_dir / "manifest.json"
            value = json.loads(manifest_path.read_text(encoding="utf-8"))
            self._wiki_manifest = value if isinstance(value, dict) else {}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            self._wiki_manifest = {}

        # A canonical bilingual registry joins the legacy sync catalog and the Wiki
        # provenance catalog. Old IDs remain aliases so pending candidates and fact
        # source_ids keep resolving after deduplication by canonical URL.
        sources = read_items("source_registry.json") or read_items("sources.json")
        if sources and any(item.get("id") for item in sources):
            self._sources = sources
        self._wiki_sources = {}
        for item in sources:
            keys = [
                item.get("source_id"),
                item.get("id"),
                *(item.get("aliases") or []),
            ]
            for key in keys:
                if key:
                    self._wiki_sources[str(key)] = item
        self._wiki_entities = read_items("entities.json")
        self._wiki_entity_by_id = {
            str(entity.get("entity_id")): entity
            for entity in self._wiki_entities
            if entity.get("entity_id")
        }
        self._wiki_facts = read_items("facts.json")
        self._wiki_relations = read_items("relations.json")
        if self._wiki_facts:
            log.info(
                "Loaded read-only NOCTURNE Wiki snapshot: %d facts, %d entities, %d sources; snapshot=%s",
                len(self._wiki_facts), len(self._wiki_entities),
                len(sources), self._wiki_manifest.get("snapshot_date", "unknown"),
            )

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

    def _cache_image_as_jpeg(self, raw: bytes, relative: Path) -> Path | None:
        if not raw or len(raw) > MAX_REMOTE_IMAGE_BYTES:
            log.warning("Game image is empty or exceeds cache limit: %s", relative)
            return None

        cached = (self._asset_cache / relative).with_suffix(".jpg").resolve()
        try:
            cached.relative_to(self._asset_cache.resolve())
        except ValueError:
            return None
        if cached.is_file():
            return cached

        try:
            with Image.open(io.BytesIO(raw)) as image:
                # Check dimensions before decoding to avoid loading oversized files.
                if (
                    image.width > 4096 or image.height > 4096
                    or image.width < 32 or image.height < 32
                ):
                    log.warning("Unexpected game image dimensions: %s", relative)
                    return None
                image.load()
                converted = image.convert("RGB")
                cached.parent.mkdir(parents=True, exist_ok=True)
                temp_path = None
                try:
                    with tempfile.NamedTemporaryFile(
                        prefix=f".{cached.name}.",
                        suffix=".tmp",
                        dir=cached.parent,
                        delete=False,
                    ) as temporary:
                        temp_path = Path(temporary.name)
                    converted.save(temp_path, format="JPEG", quality=90, optimize=True)
                    temp_path.replace(cached)
                finally:
                    if temp_path is not None:
                        temp_path.unlink(missing_ok=True)
            return cached
        except (OSError, ValueError, UnidentifiedImageError) as exc:
            log.warning("Could not normalize game image %s: %s", relative, exc)
            return None

    async def ensure_image(
        self,
        kind: str,
        entity: dict[str, Any],
        gender: str = "male",
    ) -> Path | None:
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

        # Normalize local WebP/PNG/JPEG files too. Previously local WebP assets
        # bypassed conversion and were passed directly to Telegram sendPhoto.
        local = (self.assets_dir / relative).resolve()
        try:
            local.relative_to(self.assets_dir.resolve())
        except ValueError:
            return None
        if local.is_file():
            try:
                raw = local.read_bytes()
            except OSError as exc:
                log.warning("Could not read local game image %s: %s", relative, exc)
                return None
            return self._cache_image_as_jpeg(raw, relative)

        url = f"{IMAGE_SOURCE_BASE}/{quote(relative.as_posix(), safe='/._-')}"
        try:
            async with aiohttp.ClientSession(timeout=IMAGE_TIMEOUT) as session:
                async with session.get(url) as response:
                    if response.status != 200:
                        log.warning(
                            "Game portrait not found (%s): HTTP %s",
                            relative,
                            response.status,
                        )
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

            return self._cache_image_as_jpeg(raw, relative)
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError) as exc:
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
            tags = [str(tag) for tag in (entity.get("tags") or [])]
            category_label = ITEM_CATEGORY_NAMES.get(category, category or "не указана")
            lines.append("Раздел сумки: " + html.escape(category_label))
            translated_tags = [
                ITEM_TAG_NAMES.get(tag, tag.replace("_", " "))
                for tag in tags[:8]
            ]
            if translated_tags:
                lines.append("Признаки: " + ", ".join(html.escape(tag) for tag in translated_tags))
            attribute = next(
                (ATTRIBUTE_NAMES[tag] for tag in tags if tag in ATTRIBUTE_NAMES),
                None,
            )
            if category == "book":
                if "random" in tags:
                    lines.append("Тип: случайная книга из каталога Смотрителей.")
                elif attribute:
                    lines.append(f"Тип: книга атрибута «{html.escape(attribute)}».")
                lines.append(
                    "Точное применение и текущие правила использования нужно сверять с экраном игры; "
                    "каталог подтверждает название, ID, категорию и иконку."
                )
            elif category == "talent":
                if "talent_exp" in tags:
                    lines.append("Тип: свиток опыта талантов.")
                elif "talent_stars" in tags:
                    lines.append("Тип: свиток, связанный со звёздностью таланта.")
                elif "talent_attribute" in tags:
                    lines.append(f"Тип: рукопись атрибута «{html.escape(attribute or 'не указан')}».")
                else:
                    lines.append("Тип: материал категории талантов.")
            if entity.get("icon_path"):
                lines.append("Иконка предмета есть в архивном каталоге и может быть отправлена командой /item.")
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

    def list_items(self, categories: set[str] | None = None) -> list[dict[str, Any]]:
        """Return archived item records, optionally limited to one or more catalogue categories."""
        items = self._data.get("items", [])
        selected = [
            item for item in items
            if categories is None or str(item.get("category") or "") in categories
        ]
        return sorted(
            selected,
            key=lambda item: (
                str(item.get("category") or ""),
                self._display_name("items", item).casefold(),
                int(item.get("id", 0) or 0),
            ),
        )

    def item_visual_reference_context(
        self,
        query: str = "",
        *,
        max_items: int = 72,
    ) -> str:
        """Return a bounded, query-aware slice of the static item catalogue for screenshot analysis.

        This is a visual lookup aid, never a representation of a player's actual bag.
        An uncaptioned/generic screenshot keeps the legacy books-and-talent subset.
        """
        query_text = str(query or "").casefold().replace("ё", "е")

        # Treasury exhibits are a separate game system, not entries in the bag catalogue.
        # Returning an explicit guard is safer than offering unrelated item candidates.
        treasury_query = re.search(
            r"сокровищниц\w*|музе\w*|артефакт\w*|\btreasury\b|\bartifact\w*\b|"
            r"кулак ярости|каменный цветок|жемчужин\w* мудрост\w*|"
            r"цветок синистри\w*|зов свобод\w*|изумрудн\w* зме\w*|"
            r"сапфиров\w* лотос\w*|вещ\w* изумруд\w*",
            query_text,
            re.IGNORECASE,
        )
        if treasury_query:
            return (
                "ОГРАНИЧЕНИЕ СПРАВОЧНИКА: экран Сокровищницы/Музея относится к отдельной "
                "коллекционной системе, а не к сумке. Не сопоставляй экспонаты с items.json "
                "и не называй предметы сумки экспонатами. Используй только сведения о "
                "Сокровищнице из игрового контекста и то, что действительно видно на экране."
            )

        all_categories = tuple(ITEM_CATEGORY_NAMES)
        category_patterns = {
            "book": r"книг\w*|\bbooks?\b",
            "talent": r"свитк\w*|рукопис\w*|талант\w*|\bscrolls?\b|\bscripts?\b",
            "guild_exp": r"гильд\w*|\bguild\w*|\bгвг\b|капитал\w*",
            "clothes": r"одежд\w*|медал\w*|кольц\w*|плащ\w*|наряд\w*|\bclothes\b|\boutfit\w*",
            "intimacy": r"близост\w*|\bintimac\w*|подар\w* близост\w*",
            "attraction": r"влечен\w*|\battraction\b|подар\w* влечен\w*",
            "skin": r"облик\w*|скин\w*|\bskins?\b|ткан\w* обликов",
            "league": r"лиг\w*|\bleague\b|пропуск\w* лиги",
            "coins": r"жетон\w*|монет\w*|расходник\w*|\btokens?\b|\bcoins?\b|печать\w*",
        }

        # A broad bag/inventory request deliberately opens all catalogue categories.
        broad_inventory = bool(re.search(
            r"сумк\w*|инвентар\w*|\bbag\b|\binventory\b|предмет\w*|\bвещ(?:ь|и|ей|ами)\b",
            query_text,
            re.IGNORECASE,
        ))
        categories = set(all_categories if broad_inventory else ())
        for category, pattern in category_patterns.items():
            if re.search(pattern, query_text, re.IGNORECASE):
                categories.add(category)

        # Exact IDs/names in the caption are always placed before generic category samples.
        direct_items: list[dict[str, Any]] = []
        if query_text:
            try:
                direct_items = [
                    row for kind, row in self.find_entities_in_text(query, limit=20)
                    if kind == "items"
                ]
            except (AttributeError, TypeError, ValueError):
                direct_items = []
            for item in direct_items:
                category = str(item.get("category") or "")
                if category in ITEM_CATEGORY_NAMES:
                    categories.add(category)

        # Named non-inventory screens must not receive misleading bag-item candidates.
        non_bag_screen = re.search(
            r"арен\w*|рыбалк\w*|фамильяр\w*|питомц\w*|смотрител\w*|"
            r"партн[её]р\w*|наследник\w*|маскарад\w*|алхими\w*|"
            r"банкет\w*|событи\w*|подзем\w*|нижн\w* мир|"
            r"\barena\b|\bfishing\b|\bfamiliar\w*\b|"
            r"\bunderworld\b|\bmasquerade\b|\bbanquet\b|\bevent\b",
            query_text,
            re.IGNORECASE,
        )
        if not categories and not direct_items and non_bag_screen:
            return (
                "СПРАВОЧНИК СУМКИ НЕ ПРИМЕНЯЕТСЯ К ЭТОМУ ЭКРАНУ: не подмешивай книги, "
                "свитки или предметы инвентаря в разбор Арены, Рыбалки, Фамильяров, "
                "профилей Смотрителей/партнёров и других игровых режимов. Опирайся на "
                "соответствующий игровой контекст и видимые данные скриншота."
            )

        # Preserve the old behaviour for ordinary or uncaptioned screenshot requests.
        if not categories:
            categories = {"book", "talent"}

        ordered_categories = [category for category in all_categories if category in categories]
        buckets = {
            category: self.list_items({category})
            for category in ordered_categories
        }
        try:
            budget = max(1, min(100, int(max_items)))
        except (TypeError, ValueError):
            budget = 72

        selected: list[dict[str, Any]] = []
        seen_ids: set[tuple[str, str]] = set()

        def add_item(item: dict[str, Any]) -> None:
            identity = (str(item.get("category") or ""), str(item.get("id") or item.get("name") or ""))
            if identity not in seen_ids and len(selected) < budget:
                seen_ids.add(identity)
                selected.append(item)

        for item in direct_items:
            add_item(item)

        # Round-robin across requested categories prevents one large category (for
        # example, 108 skin records) from starving every other category in a bag view.
        for offset in range(max((len(rows) for rows in buckets.values()), default=0)):
            for category in ordered_categories:
                rows = buckets.get(category, [])
                if offset < len(rows):
                    add_item(rows[offset])
                    if len(selected) >= budget:
                        break
            if len(selected) >= budget:
                break

        if not selected:
            return ""

        total_candidates = sum(len(rows) for rows in buckets.values())
        category_labels = [
            ITEM_CATEGORY_NAMES.get(category, category)
            for category in ordered_categories
        ]
        lines = [
            "АРХИВНЫЙ ВИЗУАЛЬНЫЙ СПРАВОЧНИК ПРЕДМЕТОВ (не инвентарь игрока):",
            "Подборка ограничена категориями, подходящими к подписи сообщения. "
            "Используй записи как подсказки для чтения названий и ID, а не как доказательство "
            "содержимого сумки или эффекта предмета.",
            "Категории в подборке: " + ", ".join(category_labels) + ".",
            "Сопоставляй запись только при читаемой подписи/ID либо действительно однозначном "
            "визуальном совпадении; не выводи количество предметов и наличие предметов из этого каталога.",
        ]
        for item in selected:
            item_id = item.get("id", "—")
            name = self._display_name("items", item)
            category = ITEM_CATEGORY_NAMES.get(str(item.get("category") or ""), "Предмет")
            tags = [
                ITEM_TAG_NAMES.get(str(tag), str(tag).replace("_", " "))
                for tag in (item.get("tags") or [])
                if str(tag) != "for_warden"
            ]
            tag_text = f" · {', '.join(tags[:2])}" if tags else ""
            lines.append(f"- ID {item_id}: {name} [{category}{tag_text}]")

        if len(selected) < total_candidates:
            lines.append(
                f"Показана ограниченная выборка: {len(selected)} из {total_candidates} "
                "записей выбранных категорий. Не делай вывод, что отсутствующая в списке "
                "позиция отсутствует в игре."
            )
        return "\n".join(lines)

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
                    # Very short localized names may also be ordinary Russian
                    # prepositions (e.g. Warden POE is rendered as "По").
                    # Require an explicit entity label or an exact one-word query.
                    if len(candidate_tokens) == 1 and len(candidate_tokens[0]) <= 2:
                        short_name = self._normalise(candidate)
                        exact_query = self._normalise(text) == short_name
                        explicit_label = bool(re.search(
                            r"(?:смотрител\w*|warden|геро\w*|персонаж\w*)\s+"
                            + re.escape(short_name) + r"(?![a-zа-яё0-9])",
                            raw_text,
                        ))
                        if not exact_query and not explicit_label:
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
        # This is model context, not a user-facing catalogue card. Keep useful
        # entity fields but omit archive/provenance boilerplate: the model was
        # repeating that footer in unrelated gameplay answers.
        blocks = [
            "КАТАЛОЖНЫЕ СОВПАДЕНИЯ ПО ИМЕНАМ. Используй их только если персонаж "
            "или предмет явно относится к вопросу. Не выводи из карточки награды, "
            "текущий баланс события или состояние аккаунта."
        ]
        for kind, entity in matches:
            card = self.character_card(kind, entity)
            plain = html.unescape(re.sub(r"<[^>]+>", "", card))
            plain_lines = [
                line for line in plain.splitlines()
                if not line.startswith("Справочник из архивного снимка калькулятора.")
                and not line.startswith("Источник каталога")
            ]
            blocks.append(f"[{kind}]\n" + "\n".join(plain_lines))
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

    def _guide_intent(
        self,
        query: str,
        *,
        domain_query: str | None = None,
        contextual_domain_query: str | None = None,
    ) -> str | None:
        text = (query or "").casefold().replace("ё", "е")
        entity_kinds = {kind for kind, _ in self.find_entities_in_text(query, limit=8)}
        # Explicit mode names in the current turn take precedence over generic words
        # and over modes mentioned earlier in the active conversation.
        current_mode_query = domain_query if domain_query is not None else query
        context_mode_query = (
            contextual_domain_query if contextual_domain_query is not None else query
        )
        resolved_domains = resolve_game_domains(current_mode_query, context_mode_query)
        if len(resolved_domains) > 1:
            # A deliberate cross-mode comparison must not be ranked as if one
            # of the compared modes were the only subject.
            return "general"
        for domain in resolved_domains:
            if domain in GUIDE_INTENT_TERMS:
                return domain
        asks_about_build = bool(re.search(
            r"(как|стоит ли|кого|кого лучше|чем лучше|что лучше|кто сильнее|сильнее|"
            r"сравни|сравнение|прокач|развити|талант|приоритет|билд|стратег|"
            r"связк|состав|ростер|пачк|атак|напад|"
            r"выгоднее|кого выбрать|кого развивать)",
            text,
        ))
        if re.search(
            r"(рейтинг|рейтинги|ранг|топ игроков|событи|прогноз|завтра|послезавтра|"
            r"предстоящ|расписани|календар|ranking|forecast|leaderboard)",
            text,
        ):
            return "ranking"
        if any(term in text for term in ("рыбалк", "fishing", "dark lake", "темного озера")):
            return "fishing"
        if (
            any(term in text for term in (
                "гильд", "соги", "согильди", "ги-чат", "ги чат",
                "rite of war", "bloodtide", "кровавый прилив",
            ))
            or re.search(r"\bги(?:[- ]?(?:чат\w*|магаз\w*|монет\w*))?\b", text)
            or re.search(r"\b(?:роw|р[оo]в)\b|\bгвг\b", text)
            or text.strip() in {"ги", "гв", "гм"}
        ):
            return "guild"
        if re.search(
            r"(арен\w*|arena\b|атак\w*|напад\w*|вызов\w*|реванш\w*)",
            text,
        ):
            return "arena"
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
            r"(фамильяр|питом|эволюц|мутац|скрещиван|наследован|яйц|вольер|"
            r"familiar|pet|evolution|mutation|breeding|inheritance)",
            text,
        ):
            return "pet"
        if re.search(
            r"(кровь|нектар|летуч\w*\s+мыш|ресурс|запас|накоп|экономик|"
            r"blood|nectar|bats|resource|stockpile|saving|spending)",
            text,
        ):
            return "economy"
        if asks_about_build:
            return "strategy"
        if re.search(
            r"(конклав|механик|игровые систем|гильди|арен|courtyard|conclave|guild|arena)",
            text,
        ):
            return "general"
        return None

    def retrieve_knowledge(
        self,
        query: str,
        *,
        guide_limit: int = 7,
        fact_limit: int = 20,
        domain_query: str | None = None,
        contextual_domain_query: str | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Single retrieval entry point for Russian/English guides and structured Wiki facts.

        The specialist rankers remain separate so their scoring rules stay testable,
        but every dialogue turn obtains both evidence families from one query.
        """
        query = (query or "").strip()
        if not query:
            return {"guides": [], "wiki_facts": []}
        return {
            "guides": self.search_guides(
                query, limit=guide_limit, domain_query=domain_query,
                contextual_domain_query=contextual_domain_query,
            ),
            "wiki_facts": self.search_wiki_facts(
                query, limit=fact_limit, domain_query=domain_query,
                contextual_domain_query=contextual_domain_query,
            ),
        }

    def search_guides(
        self,
        query: str,
        limit: int = 7,
        *,
        domain_query: str | None = None,
        contextual_domain_query: str | None = None,
    ) -> list[dict[str, Any]]:
        """Hybrid lexical/topic retrieval with relevant passages selected from full documents."""
        query = (query or "").strip()
        if not query or re.search(
            r"посмотри на скриншот игры|определи, что на нем показано", query, re.I
        ):
            return []
        # Player profile/status messages are not requests for guide retrieval.
        # Broad bilingual expansions (e.g. "господство") must not turn a
        # profile readout into an unrelated strategy answer.
        if re.search(
            r"^\s*(?:мой\s+)?профил[ьяею]\b|^\s*профиль\s+"
            r"[\w@.-]+\s*[,;:]?\s*(?:господств|dominance|сила|мощ|"
            r"атрибут|уровен|vip|power)\b",
            query,
            re.IGNORECASE,
        ):
            return []
        # A player profile dump is not a request for a generic strategy guide.
        # Avoid recommending a guide just because its broad synonyms overlap stats.
        if (
            re.match(r"^\s*(?:мой\s+)?(?:профиль|аккаунт)\b", query, re.IGNORECASE)
            and re.search(r"\d", query)
        ):
            return []
        query_is_russian = bool(re.search(r"[а-яё]", query, re.IGNORECASE))

        query_tokens = self._expanded_guide_tokens(query)
        current_mode_query = domain_query if domain_query is not None else query
        context_mode_query = (
            contextual_domain_query if contextual_domain_query is not None else query
        )
        query_domains = resolve_game_domains(current_mode_query, context_mode_query)
        if query_domains:
            query_tokens.update(
                self._word_tokens(domain_retrieval_terms(query_domains), remove_stop_words=True)
            )
        intent = self._guide_intent(
            query,
            domain_query=domain_query,
            contextual_domain_query=contextual_domain_query,
        )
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
        raw_query_tokens = set(self._word_tokens(query, remove_stop_words=True))
        retrieval_tokens = raw_query_tokens | entity_tokens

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
            if query_domains and not any(
                document_matches_domain(
                    domain,
                    title=title_text,
                    body=body_text,
                    source=str(doc.get("source") or ""),
                )
                for domain in query_domains
            ):
                continue
            if query_domains:
                scoped_body = extract_domain_sections(query_domains, body_text)
                if scoped_body and scoped_body != body_text:
                    body_text = scoped_body
                    doc["body"] = scoped_body
            cyrillic_count = len(re.findall(r"[а-яё]", title_text + " " + body_text, re.IGNORECASE))
            latin_count = len(re.findall(r"[a-z]", title_text + " " + body_text, re.IGNORECASE))
            doc_language = (
                "ru" if cyrillic_count >= 20 and cyrillic_count > latin_count * 1.15
                else "en" if latin_count >= 20 and latin_count > cyrillic_count * 1.15
                else "mixed"
            )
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
                # Intent alone must never force an unrelated guide into the result.
                # A direct subject match is sufficient even when the guide's wording
                # does not contain our broad category vocabulary.
                if not intent_hits and not (
                    query_title_hits or query_body_hits or entity_hits
                ):
                    continue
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

            if query_is_russian and doc_language == "ru":
                # Language is a modest tie-breaker, never a hard filter:
                # a clearly more relevant English source remains eligible.
                score += 0.35
            if score <= 0:
                continue

            doc["language"] = doc_language
            doc["relevance_score"] = round(score, 2)
            doc["matched_terms"] = sorted(
                query_title_hits | query_body_hits | intent_title_hits
                | intent_body_hits | entity_hits
            )[:16]
            excerpt_tokens = retrieval_tokens
            body_tokens_for_excerpt = set(self._word_tokens(
                body_text, remove_stop_words=True
            ))
            if not (excerpt_tokens & body_tokens_for_excerpt):
                # If only a translated/expanded term matched, use the cross-language
                # expansion as a fallback. Prefer literal query words whenever possible.
                excerpt_tokens = query_tokens | intent_tokens | entity_tokens
            # Rank excerpts on the user's actual wording first. Expanded synonyms
            # are a fallback for cross-language retrieval, not a reason to include
            # unrelated opening paragraphs just because they share broad vocabulary.
            raw_excerpt_tokens = raw_query_tokens | entity_tokens
            body_tokens_for_excerpt = set(self._word_tokens(body_text, remove_stop_words=True))
            if not (raw_excerpt_tokens & body_tokens_for_excerpt):
                raw_excerpt_tokens = query_tokens | intent_tokens | entity_tokens
            doc["excerpt"] = self._extract_relevant_excerpt(
                body_text, raw_excerpt_tokens, max_chars=2200, max_paragraphs=5
            )
            ranked.append((score, doc))

        ranked.sort(
            key=lambda item: (
                -item[0],
                str(item[1].get("title") or "").casefold(),
            )
        )
        return [
            doc for _, doc in ranked[:max(1, min(int(limit), 8))]
        ]

    def search_wiki_facts(
        self,
        query: str,
        limit: int = 14,
        *,
        domain_query: str | None = None,
        contextual_domain_query: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search the bundled Wiki facts without requiring Core v2 tables or migrations.

        Facts stay source-qualified: this method does not promote community Wiki claims
        to official truth and does not infer a live event schedule from static pages.
        """
        query = (query or "").strip()
        if not query or not self._wiki_facts:
            return []

        raw = query.casefold().replace("ё", "е")
        raw_tokens = set(self._word_tokens(query, remove_stop_words=True))
        expanded_tokens = set(raw_tokens)
        for pattern, expansion in WIKI_QUERY_EXPANSIONS:
            if re.search(pattern, raw, flags=re.IGNORECASE):
                expanded_tokens.update(
                    self._word_tokens(expansion, remove_stop_words=True)
                )
        if not expanded_tokens:
            return []

        banquet_intent = bool(re.search(r"(банкет|banquet|пир)", raw, re.IGNORECASE))
        general_event_intent = bool(re.search(
            r"(событи|ивент|event|minigame|календар|расписан|предстоящ)",
            raw, re.IGNORECASE,
        ))
        event_intent = general_event_intent or banquet_intent
        ranking_intent = bool(WIKI_RANKING_INTENT_RE.search(raw))
        strategy_intent = bool(re.search(
            r"(как лучше|кого (?:качать|развивать)|что (?:качать|развивать)|стратег|приоритет|выгодн|эффектив|куда вкладывать|план развития|совет по прокач)",
            raw, re.IGNORECASE,
        ))
        current_mode_query = domain_query if domain_query is not None else query
        context_mode_query = (
            contextual_domain_query if contextual_domain_query is not None else query
        )
        query_domains = resolve_game_domains(current_mode_query, context_mode_query)
        scored: list[tuple[float, dict[str, Any]]] = []
        for fact in self._wiki_facts:
            if query_domains and not any(
                fact_matches_domain(fact, domain) for domain in query_domains
            ):
                continue
            status = str(fact.get("status") or "unknown").casefold()
            if status in {"rejected", "false", "invalid", "superseded_rejected"}:
                continue
            source_ids = fact.get("source_ids") or []
            if not isinstance(source_ids, list):
                source_ids = []
            source_records = [
                self._wiki_sources[str(source_id)]
                for source_id in source_ids
                if str(source_id) in self._wiki_sources
            ]
            source_names = " ".join(str(source.get("name") or "") for source in source_records)
            subject_entity = self._wiki_entity_by_id.get(
                str(fact.get("subject_entity_id") or "")
            ) or {}
            localized_subject = (
                fact.get("subject_ru")
                or subject_entity.get("name_ru")
                or ""
            )
            subject_text = " ".join(filter(None, (
                str(localized_subject), str(fact.get("subject") or "")
            )))
            predicate_text = " ".join(filter(None, (
                str(fact.get("predicate_ru") or ""), str(fact.get("predicate") or "")
            )))
            value_text = " ".join(filter(None, (
                json.dumps(fact.get("value_ru"), ensure_ascii=False, default=str)
                if fact.get("value_ru") is not None else "",
                json.dumps(fact.get("value"), ensure_ascii=False, default=str),
            )))
            comment_text = " ".join(filter(None, (
                str(fact.get("comment_ru") or ""), str(fact.get("comment") or "")
            )))
            category_text = str(fact.get("category") or "")
            full_text = " ".join((
                subject_text, predicate_text, value_text, comment_text,
                category_text, source_names,
            )).casefold()
            # A banquet-specific question must not be swamped by unrelated event
            # pages that happen to mention generic words such as store or reward.
            if banquet_intent and not general_event_intent and "banquet" not in full_text and "банкет" not in full_text:
                continue

            subject_tokens = set(self._word_tokens(subject_text, remove_stop_words=True))
            predicate_tokens = set(self._word_tokens(predicate_text, remove_stop_words=True))
            value_tokens = set(self._word_tokens(value_text, remove_stop_words=True))
            comment_tokens = set(self._word_tokens(comment_text, remove_stop_words=True))
            category_tokens = set(self._word_tokens(category_text, remove_stop_words=True))
            source_tokens = set(self._word_tokens(source_names, remove_stop_words=True))

            raw_subject = raw_tokens & subject_tokens
            raw_predicate = raw_tokens & predicate_tokens
            raw_value = raw_tokens & value_tokens
            expanded_subject = (expanded_tokens - raw_tokens) & subject_tokens
            expanded_predicate = (expanded_tokens - raw_tokens) & predicate_tokens
            expanded_value = (expanded_tokens - raw_tokens) & value_tokens
            expanded_comment = (expanded_tokens - raw_tokens) & comment_tokens
            expanded_source = (expanded_tokens - raw_tokens) & source_tokens

            score = (
                5.0 * len(raw_subject)
                + 4.0 * len(raw_predicate)
                + 2.0 * len(raw_value)
                + 0.8 * len(raw_tokens & comment_tokens)
                + 2.8 * len(expanded_subject)
                + 2.2 * len(expanded_predicate)
                + 1.0 * len(expanded_value)
                + 0.3 * len(expanded_comment)
                + 0.8 * len(expanded_source)
            )
            if general_event_intent and (
                subject_text.casefold().startswith("event:")
                or category_text.casefold() in {"events", "rankings", "schedule", "event_mechanics"}
            ):
                score += 3.0
            if banquet_intent and ("banquet" in full_text or "банкет" in full_text):
                score += 5.0
            if ranking_intent and (
                "ranking" in predicate_text.casefold()
                or category_text.casefold() == "rankings"
                or "ranked" in predicate_text.casefold()
            ):
                score += 3.5
            if strategy_intent and category_text.casefold() == "strategy":
                score += 3.0
            if any("wiki" in str(source.get("name") or "").casefold() for source in source_records):
                score += 0.5

            if score <= 0:
                continue
            item = dict(fact)
            # Resolve the canonical Russian display label for user-facing context.
            # Keep the original subject and English entity ID intact for matching
            # old guides, aliases and source references.
            if localized_subject:
                item["subject_ru"] = str(localized_subject)
            item["entity_name_ru"] = str(subject_entity.get("name_ru") or "")
            item["entity_name_en"] = str(subject_entity.get("name") or "")
            item["relevance_score"] = round(score, 2)
            item["source_records"] = source_records
            scored.append((score, item))

        scored.sort(
            key=lambda pair: (
                -pair[0],
                str(pair[1].get("subject") or "").casefold(),
                str(pair[1].get("predicate") or "").casefold(),
            )
        )

        # Keep several useful mechanics per specific subject, but avoid filling a
        # broad event/ranking answer with ten facts from one event page.
        per_subject = 3 if event_intent or ranking_intent else 5
        counts: Counter[str] = Counter()
        results: list[dict[str, Any]] = []
        for _, item in scored:
            subject = str(item.get("subject") or item.get("subject_entity_id") or "unknown")
            if counts[subject] >= per_subject:
                continue
            counts[subject] += 1
            results.append(item)
            if len(results) >= max(1, min(int(limit), 20)):
                break
        return results

    def format_wiki_context(self, facts: list[dict[str, Any]], *, max_chars: int = 8_500) -> str:
        """Render exact Wiki facts with provenance and a hard warning about live status."""
        if not facts:
            return ""
        snapshot = str(self._wiki_manifest.get("snapshot_date") or "дата не указана")
        lines = [
            "ЛОКАЛЬНЫЙ WIKI-ИНДЕКС NOCTURNE (структурированные факты):",
            f"Снимок пакета: {snapshot}. Это сохранённая энциклопедическая база, не live-календарь.",
            "Community/Fandom и подробные руководства игроков — полноценная практическая база NOCTURNE. Используй их для объяснения механик, условий и стратегий уверенно; не обесценивай их из-за того, что автор не разработчик.",
            "Не приписывай материалам сообщества официальный статус разработчика. Если разные руководства расходятся, отдели устойчивую механику от версии, условий сервера или стратегии конкретного автора.",
            "Описания механик, наград и типов рейтингов можно использовать как сохранённую игровую справку; они не доказывают, что временное событие активно прямо сейчас.",
            "Материалы category=strategy — практические подходы игроков с опытом и аналитические цепочки из гайдов. Используй их для конкретных планов, приоритетов и сравнений; не называй каждую рекомендацию гипотезой.",
        ]
        for fact in facts:
            display_value = (
                fact.get("value_ru")
                if fact.get("value_ru") is not None
                else fact.get("value")
            )
            value = json.dumps(display_value, ensure_ascii=False, separators=(",", ":"), default=str)
            if len(value) > 650:
                value = value[:647] + "..."
            sources = fact.get("source_records") or []
            source_names = ", ".join(
                str(source.get("name") or source.get("source_id") or "Wiki")
                for source in sources[:3]
            ) or "источник не указан"
            source_kinds = ", ".join(sorted({
                str(source.get("type") or source.get("source_type") or "community")
                for source in sources
            }))
            metadata = [
                f"status={fact.get('status', 'unknown')}",
                f"observed_at={fact.get('observed_at') or 'не указана'}",
                f"source={source_names}",
            ]
            if source_kinds:
                metadata.append(f"source_kind={source_kinds}")
            comment = str(fact.get("comment_ru") or fact.get("comment") or "").strip()
            display_subject = (
                fact.get("subject_ru") or fact.get("subject")
                or fact.get("subject_entity_id") or "game"
            )
            display_predicate = fact.get("predicate_ru") or fact.get("predicate") or "fact"
            original_subject = str(fact.get("subject") or "")
            original_predicate = str(fact.get("predicate") or "")
            original_terms = (
                f" (original: {original_subject} / {original_predicate})"
                if (fact.get("subject_ru") or fact.get("predicate_ru"))
                and (original_subject != display_subject or original_predicate != display_predicate)
                else ""
            )
            line = (
                f"- {display_subject} / {display_predicate}: {value}{original_terms} "
                f"[{'; '.join(metadata)}]"
            )
            if comment:
                line += f" Примечание: {comment[:360]}"
            lines.append(line)
            if len("\n".join(lines)) >= max_chars:
                break
        rendered = "\n".join(lines)
        return rendered if len(rendered) <= max_chars else rendered[:max_chars - 24].rstrip() + "\n[Wiki-контекст обрезан]"

    def wiki_facts_for_expert(self, facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Expose each retrieved Wiki fact as its own evidence item to the validator."""
        offered: list[dict[str, Any]] = []
        for fact in facts[:20]:
            fact_id = str(fact.get("fact_id") or "").strip()
            if not fact_id:
                continue
            status = str(fact.get("status") or "unknown").casefold()
            if status in {"rejected", "false", "invalid", "superseded_rejected"}:
                continue
            sources = fact.get("source_records") or []
            source_text = ", ".join(
                str(source.get("name") or source.get("source_id") or "Wiki")
                for source in sources[:3]
            ) or "source unknown"
            notes = str(fact.get("comment_ru") or fact.get("comment") or "").strip()
            predicate = (
                f"{fact.get('subject_ru') or fact.get('subject') or fact.get('subject_entity_id') or 'game'} / "
                f"{fact.get('predicate_ru') or fact.get('predicate') or 'fact'}; "
                f"original={fact.get('subject') or 'game'} / {fact.get('predicate') or 'fact'}; "
                f"category={fact.get('category') or 'unknown'}; "
                f"source={source_text}; observed_at={fact.get('observed_at') or 'unknown'}"
            )
            if notes:
                predicate += f"; note={notes[:360]}"
            offered.append({
                "fact_id": f"wiki:{fact_id}",
                "status": status,
                "predicate": predicate,
                "value": (
                    fact.get("value_ru")
                    if fact.get("value_ru") is not None
                    else fact.get("value")
                ),
            })
        return offered

    def search_wiki_relations(
        self,
        query: str,
        facts: list[dict[str, Any]] | None = None,
        *,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        """Retrieve resolved ontology edges around entities named in the current query.

        Only explicitly resolved graph edges are exposed. Review candidates stay in
        the audit queue. Matching fact subjects also anchor the graph when a fact has
        a canonical entity ID whose display wording differs from the player's query.
        """
        raw = str(query or "").strip().casefold().replace("ё", "е")
        if not raw or not self._wiki_relations or not self._wiki_entity_by_id:
            return []

        anchor_scores: dict[str, float] = {}
        for fact in facts or []:
            entity_id = str(fact.get("subject_entity_id") or "").strip()
            if entity_id in self._wiki_entity_by_id:
                anchor_scores[entity_id] = max(anchor_scores.get(entity_id, 0.0), 2.0)

        for entity in self._wiki_entities:
            entity_id = str(entity.get("entity_id") or "").strip()
            if not entity_id:
                continue
            candidates = [
                entity.get("name_ru"),
                entity.get("name"),
                *(entity.get("aliases") or []),
            ]
            best_score = 0.0
            seen_names: set[str] = set()
            for candidate in candidates:
                if not isinstance(candidate, str):
                    continue
                name = candidate.strip().casefold().replace("ё", "е")
                if len(name) < 4 or name in seen_names:
                    continue
                seen_names.add(name)
                pattern = r"(?<![\w])" + re.escape(name) + r"(?![\w])"
                if re.search(pattern, raw, flags=re.UNICODE):
                    best_score = max(best_score, 2.0 + min(len(name), 36) / 18.0)
            if best_score:
                anchor_scores[entity_id] = max(anchor_scores.get(entity_id, 0.0), best_score)

        if not anchor_scores:
            return []

        ranked: list[tuple[float, dict[str, Any]]] = []
        blocked = {"rejected", "false", "invalid", "superseded_rejected"}
        for relation in self._wiki_relations:
            if str(relation.get("import_state") or "").casefold() != "resolved":
                continue
            status = str(relation.get("status") or "unknown").casefold()
            if status in blocked:
                continue
            from_id = str(relation.get("from_entity_id") or "").strip()
            to_id = str(relation.get("to_entity_id") or "").strip()
            if from_id not in self._wiki_entity_by_id or to_id not in self._wiki_entity_by_id:
                continue
            from_score = anchor_scores.get(from_id, 0.0)
            to_score = anchor_scores.get(to_id, 0.0)
            if not from_score and not to_score:
                continue

            from_entity = self._wiki_entity_by_id[from_id]
            to_entity = self._wiki_entity_by_id[to_id]
            source_ids = relation.get("source_ids") or []
            if not isinstance(source_ids, list):
                source_ids = []
            source_records = [
                self._wiki_sources[str(source_id)]
                for source_id in source_ids
                if str(source_id) in self._wiki_sources
            ]
            item = {
                "relation_id": str(relation.get("relation_id") or ""),
                "relation_type": str(relation.get("type") or relation.get("relation_type") or ""),
                "from_entity_id": from_id,
                "to_entity_id": to_id,
                "from_entity_name_ru": str(from_entity.get("name_ru") or from_entity.get("name") or from_id),
                "to_entity_name_ru": str(to_entity.get("name_ru") or to_entity.get("name") or to_id),
                "status": status,
                "comment_ru": str(relation.get("comment_ru") or relation.get("comment") or "").strip(),
                "source_records": source_records,
                "import_state": "resolved",
            }
            score = from_score + to_score + (3.0 if from_score and to_score else 0.0)
            ranked.append((score, item))

        ranked.sort(key=lambda pair: (
            -pair[0],
            str(pair[1].get("from_entity_name_ru") or "").casefold(),
            str(pair[1].get("to_entity_name_ru") or "").casefold(),
        ))
        return [item for _, item in ranked[:max(1, min(int(limit), 20))]]

    @staticmethod
    def format_wiki_relations_context(
        relations: list[dict[str, Any]],
        *,
        max_chars: int = 2_500,
    ) -> str:
        """Render resolved graph edges as compact reasoning context for the expert."""
        if not relations:
            return ""
        lines = [
            "СВЯЗИ ИЗ ЛОКАЛЬНОЙ ИГРОВОЙ ОНТОЛОГИИ:",
            "Используй направленные связи как контекст между системами; не превращай одну связь в более сильное утверждение, чем её описание.",
        ]
        for relation in relations[:12]:
            source = str(relation.get("from_entity_name_ru") or relation.get("from_entity_id") or "неизвестно")
            target = str(relation.get("to_entity_name_ru") or relation.get("to_entity_id") or "неизвестно")
            relation_type = str(relation.get("relation_type") or "связано с")
            status = str(relation.get("status") or "unknown")
            comment = str(relation.get("comment_ru") or "").strip()
            line = f"- {source} —[{relation_type}]→ {target} [уровень данных: {status}]"
            if comment:
                line += f". {comment[:280]}"
            lines.append(line)
            if len("\n".join(lines)) >= max_chars:
                break
        rendered = "\n".join(lines)
        return rendered if len(rendered) <= max_chars else rendered[:max_chars - 20].rstrip() + "\n[Связи обрезаны]"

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
        source_registry: dict[str, dict[str, Any]] = {}
        for item in self._sources:
            if not isinstance(item, dict):
                continue
            keys = [
                item.get("id"),
                item.get("source_id"),
                *(item.get("aliases") or []),
            ]
            for key in keys:
                if key:
                    source_registry[str(key)] = item
        seen: set[tuple[str, str]] = set()
        lines: list[str] = []
        for doc in docs[:4]:
            title = str(doc.get("title") or "Материал")
            raw_source = str(doc.get("source") or "")
            source_type = str(doc.get("category") or "локальный материал")
            trust = ""
            url = ""
            if raw_source.startswith(("external:", "translation:")):
                is_translation = raw_source.startswith("translation:")
                source_id = raw_source.removeprefix("translation:") if is_translation else raw_source.removeprefix("external:")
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
                if is_translation:
                    citation_label += " · русская адаптация"
                    original_type = str(source.get("source_type") or source.get("type") or "тип оригинала не указан")
                    source_type = f"русская адаптация · оригинал: {original_type}"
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
        source_registry: dict[str, dict[str, Any]] = {}
        for item in self._sources:
            if not isinstance(item, dict):
                continue
            for key in (item.get("id"), item.get("source_id"), *(item.get("aliases") or [])):
                if key:
                    source_registry[str(key)] = item
        for doc in docs:
            excerpt = str(doc.get("excerpt") or doc.get("body") or "")[:2200]
            raw_source = str(doc.get("source") or "")
            metadata = ""
            if raw_source.startswith(("external:", "translation:")):
                is_translation = raw_source.startswith("translation:")
                source_id = raw_source.removeprefix("translation:") if is_translation else raw_source.removeprefix("external:")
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
                    source_nature = "официальная публикация разработчика или магазина приложений"
                elif source_type == "official_community":
                    source_nature = "официальная площадка сообщества; учитывай автора и контекст, сообщение игрока не является заявлением разработчика"
                elif source_type in {
                    "community_guide", "third_party_guide", "third_party_blog",
                    "community_wiki", "reddit_guide", "third_party_editorial",
                }:
                    source_nature = (
                        "руководство или разбор игрового сообщества; полноценный практический источник "
                        "для механик и стратегий"
                    )
                else:
                    source_nature = "публичный игровой материал; оценивай конкретное содержание и условия"
                translation_note = (
                    "\nФормат: машинная русская адаптация оригинала; производная копия, а не независимый источник."
                    if is_translation else ""
                )
                source_notes = str(source.get("notes") or "").strip()
                notes_text = (
                    f"\nКонтекст публикации: {source_notes}"
                    if source_type == "official_community" and source_notes else ""
                )
                metadata = (
                    f"\nТип источника: {source_type}"
                    f"\nРоль материала: {source_nature}"
                    f"\nURL оригинала: {source.get('url', '')}"
                    f"{notes_text}{translation_note}"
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

    def ingest_guides(
        self,
        guides_dir: Path,
        *,
        source_namespace: str | None = None,
    ) -> int:
        """Index safe guide documents in a namespaced root and prune only its stale rows."""
        root = Path(guides_dir).resolve()
        if not root.exists() or not root.is_dir():
            return 0
        namespace = str(source_namespace or "").strip()
        if namespace and not re.fullmatch(r"[a-z0-9_-]+", namespace):
            raise ValueError("Guide source namespace must contain only lowercase letters, digits, '_' or '-'.")
        active_sources: set[str] = set()
        count = 0
        for path in sorted(root.rglob("*")):
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {".md", ".txt"}:
                continue
            relative = path.relative_to(root)
            directory_parts = {
                part.casefold().replace(" ", "-")
                for part in relative.parts[:-1]
            }
            if any(
                part.startswith(".") or part in GUIDE_EXCLUDED_DIRECTORY_NAMES
                for part in directory_parts
            ):
                continue
            if GUIDE_PRIVATE_FILENAME_RE.search(path.stem):
                continue
            try:
                resolved = path.resolve(strict=True)
                resolved.relative_to(root)
                body = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            if not body.strip() or _guide_frontmatter_is_private(body):
                continue
            relative_source = relative.as_posix()
            source = f"{namespace}:{relative_source}" if namespace else relative_source
            self.store.index_document(
                title=path.stem,
                body=body[:200_000],
                source=source,
                category="guide",
            )
            active_sources.add(source)
            count += 1
        if namespace:
            self.store.prune_guide_documents(namespace, active_sources)
        return count
