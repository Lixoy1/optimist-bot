"""Mode-aware routing and terminology guardrails for NOCTURNE.

The game has several adjacent modes that reuse Wardens and guild terminology.
This module classifies explicit mode references and prevents retrieval from
silently mixing source material from unrelated modes.
"""
from __future__ import annotations

import re
from collections.abc import Iterable


# Keep the most specific modes explicit. Generic words such as "guild", "team",
# "power", "strength", and "ranking" are not sufficient to identify a mode.
DOMAIN_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "rite_of_war": (
        re.compile(
            r"\brite\s+of\s+war\b|"
            r"\bвойн\w*\s+гильд\w*|"
            r"\bгильд\w*\s+войн\w*|"
            r"\bгвг\b|\bguild\s+war\b|\bguild\s+vs\s+guild\b",
            re.IGNORECASE,
        ),
    ),
    "fishing": (
        re.compile(
            r"\bрыбалк\w*|\bfishing\b|\bdark\s+lake(?:\s+temple)?\b|"
            r"\bтемн\w*\s+озер\w*",
            re.IGNORECASE,
        ),
    ),
    "bloodtide": (
        re.compile(
            r"\bbloodtide\b|\bкровав\w*\s+прилив\w*",
            re.IGNORECASE,
        ),
    ),
    "league": (
        re.compile(
            r"\bлига\s+смотрител\w*|\bwarden(?:s)?\s+league\b|"
            r"\bthe\s+league\b",
            re.IGNORECASE,
        ),
    ),
    "arena": (
        re.compile(
            r"\bарен[ауыей]\b|\barena\b",
            re.IGNORECASE,
        ),
    ),
    "underworld": (
        re.compile(
            r"\bнижн\w*\s+мир\b|\bunderworld\b",
            re.IGNORECASE,
        ),
    ),
    "cursed_ruins": (re.compile(r"\bпроклят\w*\s+руин\w*|\bcursed\s+ruins\b", re.IGNORECASE),),
    "web_of_shadows": (re.compile(r"\bпаутин\w*\s+тен\w*\b|\bweb\s+of\s+shadows\b", re.IGNORECASE),),
    "sinistria": (re.compile(r"\bsinistria\b|\bсинистри\w*", re.IGNORECASE),),
    "pet": (re.compile(r"\bфамильяр\w*|\bпитом\w*|\bfamiliar\w*", re.IGNORECASE),),
    "treasury": (re.compile(r"\btreasury(?:\s+system)?\b|\bсокровищниц\w*|\bмузе\w*", re.IGNORECASE),),
    "nightwings_race": (re.compile(r"\bnightwings\s+race\b|\bгонк\w*\s+ночн\w*\s+крыл\w*", re.IGNORECASE),),
}

DOMAIN_ORDER = (
    "rite_of_war",
    "fishing",
    "bloodtide",
    "league",
    "arena",
    "underworld",
    "cursed_ruins",
    "web_of_shadows",
    "sinistria",
    "pet",
    "treasury",
    "nightwings_race",
)

DOMAIN_LABELS_RU = {
    "rite_of_war": "Война гильдий (Rite of War)",
    "fishing": "Рыбалка (Dark Lake Temple)",
    "bloodtide": "Кровавый прилив (Bloodtide)",
    "league": "Лига Смотрителей (Warden League)",
    "arena": "Арена (Arena)",
    "underworld": "Нижний мир (Underworld)",
    "cursed_ruins": "Проклятые руины (Cursed Ruins)",
    "web_of_shadows": "Паутина теней (Web of Shadows)",
    "sinistria": "Синистрия (Sinistria)",
    "pet": "Фамильяры и питомцы (Familiars)",
    "treasury": "Сокровищница / Музей (Treasury System)",
    "nightwings_race": "Гонка Ночных Крыльев (Nightwings Race)",
}

# Document matching is intentionally stricter than query matching. A guide that
# merely mentions an Arena Trophy as a reward in the Rite of War section must not
# become an Arena guide.
DOCUMENT_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "rite_of_war": (
        re.compile(
            r"\brite\s+of\s+war\b|\bguild\s+war\b|\bguild\s+vs\s+guild\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\bвойн\w*\s+гильд\w*|\bгильд\w*\s+войн\w*|\bгвг\b",
            re.IGNORECASE,
        ),
    ),
    "fishing": (
        re.compile(r"\bрыбалк\w*|\bfishing\b|\bdark\s+lake(?:\s+temple)?\b", re.IGNORECASE),
    ),
    "bloodtide": (
        re.compile(r"\bbloodtide\b|\bкровав\w*\s+прилив\w*", re.IGNORECASE),
    ),
    "league": (
        re.compile(r"(?im)^#{1,6}\s*.*(?:лига\s+смотрител|warden(?:s)?\s+league|the\s+league)"),
        re.compile(r"\bлига\s+смотрител\w*|\bwarden(?:s)?\s+league\b", re.IGNORECASE),
    ),
    "arena": (
        re.compile(r"(?im)^#{1,6}\s*.*(?:\bарен[ауыей]\b|\barena\b)"),
        re.compile(r"\bарена\b|\barena\s+(?:skills|buffs|challenge|call)\b", re.IGNORECASE),
    ),
    "underworld": (
        re.compile(r"(?im)^#{1,6}\s*.*(?:нижн\w*\s+мир|underworld)"),
        re.compile(r"\bнижн\w*\s+мир\b|\bunderworld\b", re.IGNORECASE),
    ),
    "cursed_ruins": (
        re.compile(r"(?im)^#{1,6}\s*.*(?:проклят\w*\s+руин\w*|cursed\s+ruins)"),
        re.compile(r"\bпроклят\w*\s+руин\w*|\bcursed\s+ruins\b", re.IGNORECASE),
    ),
    "web_of_shadows": (
        re.compile(r"(?im)^#{1,6}\s*.*(?:паутин\w*\s+тен\w*|web\s+of\s+shadows)"),
        re.compile(r"\bпаутин\w*\s+тен\w*\b|\bweb\s+of\s+shadows\b", re.IGNORECASE),
    ),
    "sinistria": (
        re.compile(r"(?im)^#{1,6}\s*.*(?:синистри\w*|sinistria)"),
        re.compile(r"\bсинистри\w*|\bsinistria\b", re.IGNORECASE),
    ),
    "pet": (
        re.compile(r"(?im)^#{1,6}\s*.*(?:фамильяр\w*|питом\w*|familiar\w*)"),
        re.compile(r"\bфамильяр\w*|\bпитом\w*|\bfamiliar\w*", re.IGNORECASE),
    ),
    "treasury": (
        re.compile(r"(?im)^#{1,6}\s*.*(?:сокровищниц\w*|музе\w*|treasury)"),
        re.compile(r"\bсокровищниц\w*|\bмузе\w*|\btreasury\b", re.IGNORECASE),
    ),
    "nightwings_race": (
        re.compile(r"(?im)^#{1,6}\s*.*(?:гонк\w*\s+ночн\w*\s+крыл\w*|nightwings\s+race)"),
        re.compile(r"\bгонк\w*\s+ночн\w*\s+крыл\w*|\bnightwings\s+race\b", re.IGNORECASE),
    ),
}

DOMAIN_SECTION_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "rite_of_war": (
        re.compile(r"rite\s+of\s+war|войн\w*\s+гильд|гильд\w*\s+войн", re.IGNORECASE),
    ),
    "fishing": (
        re.compile(r"рыбалк|fishing|dark\s+lake|темн\w*\s+озер", re.IGNORECASE),
    ),
    "bloodtide": (
        re.compile(r"bloodtide|кровав\w*\s+прилив", re.IGNORECASE),
    ),
    "league": (
        re.compile(r"лига\s+смотрител|warden(?:s)?\s+league|the\s+league", re.IGNORECASE),
    ),
    "arena": (
        re.compile(r"арен[ауыей]|arena", re.IGNORECASE),
    ),
    "underworld": (
        re.compile(r"нижн\w*\s+мир|underworld", re.IGNORECASE),
    ),
    "cursed_ruins": (re.compile(r"проклят\w*\s+руин|cursed\s+ruins", re.IGNORECASE),),
    "web_of_shadows": (re.compile(r"паутин\w*\s+тен\w*|web\s+of\s+shadows", re.IGNORECASE),),
    "sinistria": (re.compile(r"синистри|sinistria", re.IGNORECASE),),
    "pet": (re.compile(r"фамильяр|питом|familiar|pet", re.IGNORECASE),),
    "treasury": (re.compile(r"сокровищниц|музе|treasury", re.IGNORECASE),),
    "nightwings_race": (re.compile(r"гонк\w*\s+ночн\w*\s+крыл|nightwings\s+race", re.IGNORECASE),),
}


def extract_domain_sections(domains: Iterable[str], body: str) -> str:
    """When a guide contains multiple modes, keep only the matching Markdown sections."""
    lines = str(body or "").splitlines()
    headings: list[tuple[int, int, str]] = []
    for index, line in enumerate(lines):
        match = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line.strip())
        if match:
            headings.append((index, len(match.group(1)), match.group(2)))

    if not headings:
        return str(body or "")

    selected: list[str] = []
    for domain in domains:
        patterns = DOMAIN_SECTION_PATTERNS.get(domain, ())
        for heading_index, level, title in headings:
            if not any(pattern.search(title) for pattern in patterns):
                continue
            end = len(lines)
            for next_index, next_level, _ in headings:
                if next_index > heading_index and next_level <= level:
                    end = next_index
                    break
            section = "\n".join(lines[heading_index:end]).strip()
            if section and section not in selected:
                selected.append(section)

    # A mode-specific guide may have no dedicated subsection because its entire
    # document is about one mode. In that case preserve the full guide.
    return "\n\n".join(selected) if selected else str(body or "")


DOMAIN_RETRIEVAL_TERMS = {
    "rite_of_war": (
        "Война гильдий Rite of War RoW подготовка регистрация карта "
        "две команды по пять Смотрителей Wardens Dominance здоровье атака защита "
        "гильдейские роли Warrior Dominator Sentinel Striker Reaper Guildmaster "
        "Officer Stamina башня сторожевая башня Watchtower Outpost Tower Fortress Citadel"
    ),
    "fishing": (
        "рыбалка Fishing Dark Lake Temple поклёвка улов подсечка Сила Strength Power "
        "Смотрители Wardens Dark Lake Coins Waterlogged Treasure"
    ),
    "bloodtide": (
        "Кровавый прилив Bloodtide Смотритель Warden Power удар атака монстр карта "
        "Гильдейские монеты очки пожертвований"
    ),
    "league": (
        "Лига Смотрителей Warden League атрибут конкурс категория Novice Intermediate Advanced "
        "пять Смотрителей Talent EXP Престиж"
    ),
    "arena": (
        "Арена Arena вызов Random Direct Revenge Hunt Arena Skills Arena Buffs "
        "флаги PvP Смотрители Wardens"
    ),
    "underworld": (
        "Нижний мир Underworld области узлы Soul Crystals Wells of Tears Corpseshrooms "
        "Партнёр Смотрители помощник навыки рейд"
    ),
    "cursed_ruins": (
        "Проклятые руины Cursed Ruins этаж клетки сундук лестница выход летучие мыши Bats маршрут бюджет стоимость награды"
    ),
    "web_of_shadows": (
        "Паутина теней Web of Shadows отправка диспетчеризация Dispatch Смотрители Wardens Strength Allure Intellect Spirit Auto Dispatch"
    ),
    "sinistria": (
        "Синистрия Sinistria Journey Путь Coven Ковен Coalition Коалиция Citadel Infirmary Ghoul Ledger Altar Rally мосты"
    ),
    "pet": (
        "Фамильяры питомцы Familiars Conjunction яйцо инкубатор мутация наследование Узы эволюция Аркада Палата порталов Phoenix Феникс"
    ),
    "treasury": (
        "Сокровищница Музей Treasury System артефакты экспонаты витрины наборы очки Treasury Points коллекция благословения испытания"
    ),
    "nightwings_race": (
        "Гонка Ночных Крыльев Nightwings Race Nectar Guild Energy Stamina личные очки очки гильдии фазы пожертвования координация"
    ),
}

DOMAIN_GUARDRAILS = {
    "rite_of_war": (
        "Это отдельный режим карты/войны гильдий. Не подмешивай правила Арены, Лиги, "
        "Bloodtide, Рыбалки или Нижнего мира.",
        "Разделяй две разные сущности: боевые команды Смотрителей игрока и специальные "
        "роли участника гильдии. В руководстве модератора за май 2025 описаны две команды "
        "по пять Смотрителей на игрока; Dominator, Sentinel, Striker и Reaper — роли "
        "игроков гильдии, назначаемые Guildmaster/Officers, а не классы Смотрителей.",
        "В том же community-руководстве для команд Rite of War используется Dominance; "
        "суммарная Dominance Смотрителей команды описана как её запас здоровья. Не "
        "подменяй Dominance параметром Power и не переноси формулы из других режимов.",
        "Автозаполнение «пять самых сильных по Dominance в первую команду, следующие пять "
        "во вторую» — описанный вариант автозаполнения, а не универсальная оптимальная "
        "тактика. Руководство прямо говорит, что распределение зависит от размера ростера; "
        "сильному игроку может быть выгодно балансировать две команды, а второй команде "
        "нужна достаточная сила для создания маршрутов.",
        "Общая Dominance гильдии на карте в старом community guide — сумма показателей "
        "десяти Смотрителей каждого участника, включая неактивных. Она не доказывает "
        "боевое преимущество и не позволяет предсказать победителя: не учитывает распределение "
        "силы по игрокам и фактическую активность. Не ранжируй гильдии по этой цифре.",
        "Community guide 2025 описывает проверку суммарной Dominance защитников и расход "
        "Stamina на каждого защитника. Это историческое описание; точные лимиты, стоимость "
        "и правила возврата проверяй по текущему экрану Rite of War.",
        "Числа, расписания и бонусы ролей из руководства 2025 года маркируй как community "
        "сведения, подлежащие проверке по текущему экрану. Официальное обновление 1.053.006 "
        "подтверждает только начисление Guild Ranking points за занятие Watchtowers; не "
        "отождествляй автоматически Watchtowers с объектом Tower II из старых гайдов.",
        "Если просят персонально распределить Смотрителей, сначала объясни принцип двух "
        "команд. Для точной раскладки нужны Dominance доступных Смотрителей и цель "
        "распределения (сбалансировать две команды или усилить первую). Не выдумывай ростер.",
    ),
    "fishing": (
        "Рыбалка — отдельная активность Dark Lake Temple. Не переносить сюда боевую "
        "логику Войны гильдий или Bloodtide.",
        "В сохранённых источниках для вытягивания рыбы встречаются разные формулировки: "
        "Strength/Сила в одном старом Wiki и Power в другом руководстве. Не объявляй "
        "их синонимами. Сверяй конкретный показатель с текущим экраном; если от этого "
        "зависит совет, попроси скриншот или точное название параметра.",
        "Награды и бонусы из старых руководств не обещай как гарантированные текущие "
        "значения; указывай, что это community/историческое описание.",
    ),
    "bloodtide": (
        "Bloodtide — отдельный режим. Сохранённое руководство связывает удар Смотрителя "
        "с Power, но полная формула урона не раскрыта.",
        "Не подменяй Power показателем Dominance из Rite of War и не переноси сюда "
        "механику двух команд по пять Смотрителей.",
        "Отделяй число ударов/попыток, награды и расходуемые предметы; старые лимиты "
        "проверяй по текущему экрану.",
    ),
    "league": (
        "Warden League — отдельное соревнование по атрибутам Смотрителей. Не смешивай "
        "его с распределением двух команд Rite of War и ролями участников гильдии.",
        "Число заявляемых Смотрителей, категории и блокировки участия в базе происходят "
        "из community Wiki; маркируй их как сведения источника, если текущий экран не проверен.",
    ),
    "arena": (
        "Arena — отдельный PvP-режим с собственными вызовами, навыками и баффами. "
        "Не применяй к нему роли Dominator/Sentinel/Striker/Reaper из Rite of War.",
        "Power, Arena Skills и Arena Buffs нельзя автоматически сводить к Dominance; "
        "используй только те показатели, которые подтверждены материалом именно об Arena.",
    ),
    "underworld": (
        "Underworld — отдельная система вылазок и узлов. Не использовать составы и "
        "правила перемещения из Rite of War как правила Нижнего мира.",
        "Подбор команды зависит от типа узла и нужной награды; не своди успешность "
        "вылазки к единственной сумме Dominance или Power, если источник этого не доказывает.",
    ),
    "cursed_ruins": (
        "Проклятые руины — отдельная трата летучих мышей на клетки и продвижение по этажам. Не смешивай её с обычным Исследованием.",
        "Маршрут к выходу и выбор сундуков — стратегия сообщества, не гарантированно лучший путь. Сравни цену шага, награду и шкалу события.",
        "Не называй фиксированный бюджет Bats без данных аккаунта и текущего экрана.",
    ),
    "web_of_shadows": (
        "Паутина теней — отдельная отправка Смотрителей под профильные задачи. Не путай её с перемещением гильдейских отрядов или захватом узлов Нижнего мира.",
        "Подбирай Смотрителя по таланту нужного ресурса; сравнивай ручную расстановку с Auto Dispatch и смотри фактическую награду.",
        "Лимиты и число отправок в старых гайдах относятся к их версии.",
    ),
    "sinistria": (
        "Синистрия — отдельная межсерверная война со своей картой, Ковенами/Коалициями, логистикой и страницей Journey. Не переноси сюда правила Войны гильдий.",
        "Числа мостов, лечения, уровней Ledger/Altar и длительности события должны иметь привязку к версии.",
    ),
    "pet": (
        "Фамильяры/питомцы — отдельная система: обычное выведение, временное Conjunction, эволюция, Аркада, Двор, Палата порталов и события питомцев могут иметь разные правила.",
        "Не смешивай наследование обычного яйца с эволюцией мутанта или наградами Палаты порталов. Проверяй тип Узы и свободные слоты.",
    ),
    "treasury": (
        "Сокровищница/Музей — отдельная система коллекции экспонатов и благословений, не своди её автоматически к обычной прокачке Смотрителей.",
        "Разделяй Экспонаты, Витрины, Наборы, Испытания и Очки сокровищницы. Не выводи точные бонусы из краткого описания обновления.",
    ),
    "nightwings_race": (
        "Гонка Ночных Крыльев — отдельное исторически описанное гильдейское событие. Не используй даты и часы из старого гайда как текущее расписание.",
        "Разделяй пожертвования Нектара, Энергию гильдии, Выносливость, личные очки и очки гильдии.",
    ),
}


def detect_game_domains(query: str) -> tuple[str, ...]:
    """Return all explicitly named game modes in deterministic specificity order."""
    text = str(query or "").casefold().replace("ё", "е")
    if not text.strip():
        return ()
    matched = [
        domain
        for domain in DOMAIN_ORDER
        if any(pattern.search(text) for pattern in DOMAIN_PATTERNS[domain])
    ]
    return tuple(matched)


def latest_explicit_user_domain_context(
    history: list[dict],
    current_query: str,
    *,
    is_followup: bool = False,
) -> str:
    """Find the last explicit game mode named by the user, but only for a follow-up."""
    if not is_followup or detect_game_domains(current_query):
        return ""
    for item in reversed(history[-8:]):
        if item.get("role") != "user":
            continue
        content = str(item.get("content") or "")
        if detect_game_domains(content):
            return content
    return ""


def resolve_game_domains(current_query: str, contextual_query: str = "") -> tuple[str, ...]:
    """Prefer a mode explicitly named in the current turn; use history only for follow-ups."""
    current = detect_game_domains(current_query)
    return current or detect_game_domains(contextual_query)


def document_matches_domain(
    domain: str,
    *,
    title: str = "",
    body: str = "",
    source: str = "",
) -> bool:
    """Require mode-specific evidence before a guide can serve a mode-specific query."""
    patterns = DOCUMENT_PATTERNS.get(str(domain))
    if not patterns:
        return True
    content = "\n".join((str(title or ""), str(source or ""), str(body or "")))
    return any(pattern.search(content) for pattern in patterns)


def fact_matches_domain(fact: dict, domain: str) -> bool:
    """Match a structured fact to a mode using explicit domain metadata or its own wording."""
    explicit = fact.get("domain_id")
    if explicit:
        values = {str(explicit)} if isinstance(explicit, str) else {
            str(item) for item in explicit if item is not None
        }
        return domain in values

    subject_entity = str(fact.get("subject_entity_id") or "")
    mode_entity_ids = {
        "rite_of_war": ("event_rite_of_war", "feature_rite_of_war"),
        "fishing": ("event_fishing", "activity_fishing", "system_fishing"),
        "bloodtide": ("event_bloodtide", "game_system_bloodtide"),
        "league": ("event_warden_league", "event_league"),
        "arena": ("event_arena", "game_system_arena"),
        "underworld": ("event_underworld", "module_underworld"),
        "cursed_ruins": ("game_mode_cursed_ruins",),
        "web_of_shadows": ("game_mode_web_of_shadows",),
        "sinistria": ("game_system_sinistria", "event_sinistria"),
        "pet": ("game_system_familiars", "game_system_familiar_arcade", "game_system_familiar_evolution", "game_mode_familiar_derby", "familiar"),
        "treasury": ("feature_treasury_system", "resource_treasury_points", "game_system_treasury_exhibits", "game_system_treasury_showcases", "game_system_treasury_sets", "game_system_treasury_challenges"),
        "nightwings_race": ("event_nightwings_race",),

    }
    if any(subject_entity == item or subject_entity.startswith(item + "_") for item in mode_entity_ids.get(domain, ())):
        return True

    subject = " ".join(str(fact.get(key) or "") for key in ("subject", "subject_ru"))
    predicate = " ".join(str(fact.get(key) or "") for key in ("predicate", "predicate_ru"))
    value = " ".join(
        str(fact.get(key) or "")
        for key in ("value", "value_ru", "comment", "comment_ru", "category")
    )
    return document_matches_domain(
        domain,
        title=subject + " " + predicate,
        body=value,
        source=" ".join(str(item) for item in (fact.get("source_ids") or [])),
    )


def domain_retrieval_terms(domains: Iterable[str]) -> str:
    """Return vocabulary that helps excerpt selection after a domain is locked."""
    return " ".join(
        DOMAIN_RETRIEVAL_TERMS[domain]
        for domain in domains
        if domain in DOMAIN_RETRIEVAL_TERMS
    )


def format_game_domain_context(
    query: str,
    docs: list[dict] | None = None,
    *,
    contextual_query: str = "",
) -> str:
    """Build a compact no-cross-mode contract for the current expert turn."""
    domains = resolve_game_domains(query, contextual_query)
    if not domains:
        return ""
    lines = [
        "МАРШРУТИЗАЦИЯ ИГРОВОГО ВОПРОСА:",
        "Явно распознанные режимы и системы: " + "; ".join(DOMAIN_LABELS_RU[item] for item in domains) + ".",
        "Сначала отвечай по механике именно этих режимов. Не переноси параметры, роли, "
        "составы, стоимость действий или награды из соседней активности только из-за "
        "совпадения слов «Смотритель», «команда», «сила» или «гильдия».",
    ]
    for domain in domains:
        lines.append(f"\nГРАНИЦЫ ДОМЕНА — {DOMAIN_LABELS_RU[domain]}:")
        lines.extend(f"- {item}" for item in DOMAIN_GUARDRAILS[domain])
    if docs is not None:
        matched = [
            str(item.get("title") or item.get("source") or "без названия")
            for domain in domains
            for item in docs
            if document_matches_domain(
                domain,
                title=str(item.get("title") or ""),
                body=str(item.get("body") or item.get("excerpt") or ""),
                source=str(item.get("source") or ""),
            )
        ]
        if matched:
            lines.append(
                "\nРежимно-релевантные документы, фактически переданные в контекст: "
                + "; ".join(dict.fromkeys(matched[:8]))
                + "."
            )
        else:
            lines.append(
                "\nДля распознанного режима не найдено режимно-релевантного руководства. "
                "Не достраивай отсутствующую механику по соседним режимам; назови пробел "
                "и задай один точный уточняющий вопрос, если без него нельзя помочь."
            )
    return "\n".join(lines)
