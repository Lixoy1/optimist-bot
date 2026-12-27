"""Single source of truth for Optimist v3 feature and command navigation."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal, Mapping


ChatScope = Literal["private", "group"]
Permission = Literal["user", "group_admin", "owner"]
FeatureStatus = Literal["current", "planned"]


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    id: str
    title: str
    description: str
    category: str
    commands: tuple[str, ...] = ()
    scopes: tuple[ChatScope, ...] = ("private", "group")
    permission: Permission = "user"
    status: FeatureStatus = "current"
    menu_visible: bool = True
    default_enabled: bool = True


_SPECS = (
    FeatureSpec(
        "chat.reply", "Общение", "Ответы на обращение и сообщения в контексте беседы.",
        "chat", scopes=("private", "group"), menu_visible=True,
    ),
    FeatureSpec(
        "chat.proactive", "Активность", "Отдельные настройки реакций, стикеров и самостоятельных ответов.",
        "chat", scopes=("group",), permission="group_admin", status="current",
    ),
    FeatureSpec(
        "chat.sleep", "Сон и тишина", "Временное отключение активности Optimist в группе.",
        "chat", scopes=("group",),
        permission="group_admin",
    ),
    FeatureSpec(
        "persona.select", "Характер", "Выбор одной из личностей Optimist.",
        "personas", scopes=("private", "group"),
        permission="group_admin",
    ),
    FeatureSpec(
        "persona.noir", "Optimist Noir", "Поэзия, песни, романтика и авторский творческий режим.",
        "creative", commands=("noir",), scopes=("private",), permission="owner",
        status="planned",
    ),
    FeatureSpec(
        "creative.archive", "Мои тексты", "Приватный архив оригинальных песен, стихов и черновиков.",
        "creative", commands=("works", "import_work"), scopes=("private",),
        permission="owner", status="planned",
    ),
    FeatureSpec(
        "creative.rhyme", "Рифмы и редактура", "Поиск рифм, варианты строк и работа с песенной формой.",
        "creative", commands=("find_rhyme",), scopes=("private",),
        permission="owner", status="planned",
    ),
    FeatureSpec(
        "creative.image", "Рисование", "Генерация изображений и визуальных идей по запросу.",
        "create", scopes=("private", "group"),
    ),
    FeatureSpec(
        "creative.sticker_image", "Картинка для стикера", "Генерация изображения в формате стикерной идеи.",
        "create", scopes=("private", "group"), status="current",
    ),
    FeatureSpec(
        "chat.summary", "Сводка чата", "Резюме обсуждения, решений и открытых вопросов.",
        "group_tools", commands=("summary",), scopes=("private", "group"),
    ),
    FeatureSpec(
        "chat.missed", "Что я пропустил", "Краткая сводка недавних событий беседы.",
        "group_tools", commands=("missed", "catchup"), scopes=("private", "group"),
    ),
    FeatureSpec(
        "chat.analyze", "Мафиозный анализ", "Развлекательный анализ переписки в стиле мафии.",
        "entertainment", commands=("analyze",), scopes=("group",),
    ),
    FeatureSpec(
        "game.mafia", "Партия в Мафию", "Полноценная партия с ролями, фазами и голосованием.",
        "entertainment", commands=("mafia", "mafia_stop"), scopes=("group",),
        permission="group_admin", status="planned",
    ),
    FeatureSpec(
        "entertainment.horoscope", "Гороскоп", "Развлекательный общий или персональный гороскоп.",
        "entertainment", commands=("horoscope",), scopes=("private", "group"),
    ),
    FeatureSpec(
        "entertainment.morning", "Утреннее сообщение", "Плановое приветствие в группе.",
        "entertainment", scopes=("group",), permission="group_admin",
    ),
    FeatureSpec(
        "social.reactions", "Реакции", "Контекстные эмодзи-реакции на сообщения.",
        "social", scopes=("group",), permission="group_admin",
    ),
    FeatureSpec(
        "social.flirt_lore", "Лор и флирт", "Публичная легенда Optimist и управление групповой игривой манерой.",
        "social", commands=("groupflirton", "groupflirtoff"), scopes=("group",),
        permission="group_admin", status="current",
    ),
    FeatureSpec(
        "social.flirt_participation", "Мои границы флирта", "Личный opt-in/opt-out адресного флирта в группе и приватном чате.",
        "social", commands=("flirton", "flirtoff"), scopes=("private", "group"),
        status="current",
    ),
    FeatureSpec(
        "social.stickers", "Стикеры", "Коллекция и контекстная отправка стикеров группы.",
        "social", scopes=("group",), permission="group_admin",
    ),
    FeatureSpec(
        "social.rating", "Рейтинг общения", "Развлекательная оценка активности участников.",
        "social", commands=("myrating", "rating"), scopes=("group",),
    ),
    FeatureSpec(
        "social.graph", "Карта общения", "Карта фактических reply-связей группы.",
        "social", commands=("social", "connections"), scopes=("group",),
    ),
    FeatureSpec(
        "social.awards", "Награды недели", "Еженедельные игровые награды за активность.",
        "social", commands=("awards",), scopes=("group",),
    ),
    FeatureSpec(
        "social.awards_settings", "Настройки наград", "Включение и отключение недельных наград.",
        "social", commands=("awards_on", "awards_off"), scopes=("group",),
        permission="group_admin",
    ),
    FeatureSpec(
        "finance.rates", "Курсы", "Информационные курсы валют и криптовалют.",
        "finance", commands=("rates", "rate"), scopes=("private", "group"),
    ),
    FeatureSpec(
        "finance.alerts", "Криптоалерты", "Личные ценовые уведомления по выбранным активам.",
        "finance", commands=("alert", "alerts", "delalert"), scopes=("private", "group"),
    ),
    FeatureSpec(
        "system.help", "Справка", "Полный список доступных команд и функций.",
        "system", commands=("help", "start", "menu"), scopes=("private", "group"),
    ),
    FeatureSpec(
        "system.status", "Статус", "Краткое состояние бота и подключённых функций.",
        "system", commands=("status",), scopes=("private", "group"),
    ),
    FeatureSpec(
        "system.diagnostics", "Диагностика", "Безопасная проверка API, хранилища и генерации.",
        "system", commands=("diagnose",), scopes=("private",), permission="owner",
    ),
    FeatureSpec(
        "system.miniapp", "Optimist Studio", "Веб-панель настроек и творческая студия.",
        "system", scopes=("private", "group"), status="planned",
    ),
)


FEATURES: Final[Mapping[str, FeatureSpec]] = MappingProxyType({
    spec.id: spec for spec in _SPECS
})


@dataclass(frozen=True, slots=True)
class FeatureAccess:
    chat_type: Literal["private", "group", "supergroup"]
    is_group_admin: bool = False
    is_owner: bool = False


def is_feature_available(feature: FeatureSpec, access: FeatureAccess) -> bool:
    scope = "private" if access.chat_type == "private" else "group"
    if scope not in feature.scopes:
        return False
    if feature.permission == "owner":
        return scope == "private" and access.is_owner
    if feature.permission == "group_admin":
        if scope == "group":
            return access.is_group_admin
        return True
    return True


def visible_features(
    access: FeatureAccess,
    *,
    include_planned: bool = False,
    menu_only: bool = False,
) -> tuple[FeatureSpec, ...]:
    return tuple(
        feature
        for feature in FEATURES.values()
        if (include_planned or feature.status == "current")
        and (not menu_only or feature.menu_visible)
        and is_feature_available(feature, access)
    )


def command_catalog(
    access: FeatureAccess,
    *,
    include_planned: bool = False,
) -> tuple[dict[str, str], ...]:
    """Return unique BotCommand-safe command descriptions for the current access."""
    seen: set[str] = set()
    commands: list[dict[str, str]] = []
    for feature in visible_features(access, include_planned=include_planned):
        for command in feature.commands:
            if command in seen:
                continue
            seen.add(command)
            commands.append({
                "command": command,
                "description": feature.description[:256],
            })
    return tuple(commands)


def menu_categories(
    access: FeatureAccess,
    *,
    include_planned: bool = False,
) -> dict[str, tuple[FeatureSpec, ...]]:
    result: dict[str, list[FeatureSpec]] = {}
    for feature in visible_features(
        access,
        include_planned=include_planned,
        menu_only=True,
    ):
        result.setdefault(feature.category, []).append(feature)
    return {key: tuple(value) for key, value in result.items()}
