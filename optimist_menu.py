"""Curated, section-based Telegram navigation for Optimist.

The menu is a presentation layer over existing callbacks. It does not duplicate
business logic or change chat-scoped settings.
"""
from __future__ import annotations

from typing import Any

from aiogram import F
from aiogram.types import BotCommand, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup


def _button(text: str, callback: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=callback)


def _markup(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _nav_footer(back: str = "nav:root") -> list[InlineKeyboardButton]:
    return [_button("⬅️ Назад", back), _button("✖️ Закрыть", "close_menu")]


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return _markup([
        [_button("🎭 Личность", "nav:personas"), _button("⚙️ Настройки группы", "settings")],
        [_button("💬 Возможности", "nav:tools"), _button("📊 Статистика", "nav:stats")],
        [_button("💰 Финансы", "nav:finance"), _button("🛡 Управление группой", "group_admin_open")],
        [_button("❔ Справка", "help_menu"), _button("✖️ Закрыть", "close_menu")],
    ])


def _page(app: Any, key: str) -> tuple[str, InlineKeyboardMarkup]:
    if key == "personas":
        rows = [
            [_button("😊 Оптимист", "mood_optimist"), _button("😔 Пессимист", "mood_pessimist")],
            [_button("🤣 Юморист", "mood_humor"), _button("🌒 Optimist Noir", "mood_optimist_noir")],
            [_button("📉 Спец по схемам", "mood_investor_genius"), _button("🕴️ Ведущий Мафии", "mood_mafioso")],
        ]
        return "🎭 <b>Личность Optimist</b>\n\nВыбери характер для этого чата. В группе смена личности доступна администраторам.", _markup(rows + [_nav_footer()])
    if key == "tools":
        rows = [
            [_button("📝 Резюме беседы", "summary_menu")],
            [_button("🌐 Гороскоп", "nav:horoscope"), _button("🧵 Новая тема", "nav:topic")],
            [_button("🏆 Награды группы", "nav:awards"), _button("👥 Социальная статистика", "nav:social")],
        ]
        return "💬 <b>Возможности</b>\n\nИнструменты для беседы, групповой активности и личных сценариев.", _markup(rows + [_nav_footer()])
    if key == "stats":
        rows = [
            [_button("📈 Статистика чата", "nav:stats_command")],
            [_button("🤝 Мой рейтинг", "my_rating_menu"), _button("🌐 Рейтинг чата", "chat_rating_menu")],
            [_button("📝 Резюме", "summary_menu")],
        ]
        return "📊 <b>Статистика и активность</b>\n\nДанные текущего чата и твоя активность в нём.", _markup(rows + [_nav_footer()])
    if key == "finance":
        rows = [
            [_button("💱 Курсы валют", "rates_menu")],
            [_button("🔔 Мои ценовые алерты", "nav:alerts")],
            [_button("➕ Создать BTC/USDT-алерт", "nav:alert_help")],
        ]
        return "💰 <b>Финансы</b>\n\nКурсы и персональные уведомления о цене BTC/USDT.", _markup(rows + [_nav_footer()])
    if key == "horoscope":
        return "🔮 <b>Гороскоп</b>\n\nИспользуй команду /horoscope или напиши «гороскоп на сегодня».", _markup([_nav_footer("nav:tools")])
    if key == "topic":
        return "🧵 <b>Отдельная тема диалога</b>\n\nВ личном чате: /topic Название. Функция доступна, если темы включены на сервере.", _markup([_nav_footer("nav:tools")])
    if key == "awards":
        return "🏆 <b>Награды группы</b>\n\nКоманда /awards показывает недельные награды. Администратор может включить или выключить их командами /awards_on и /awards_off.", _markup([_nav_footer("nav:tools")])
    if key == "social":
        return "👥 <b>Социальная статистика</b>\n\nКоманда /social показывает, кто с кем чаще общается в этом чате.", _markup([_nav_footer("nav:tools")])
    if key == "alerts":
        return "🔔 <b>Ценовые алерты</b>\n\nКоманда /alerts показывает твои активные уведомления. Удаление: /delalert НОМЕР.", _markup([_nav_footer("nav:finance")])
    if key == "alert_help":
        return "➕ <b>Создание алерта</b>\n\nПример: /alert BTC выше 100000 или /alert BTC ниже 90000.", _markup([_nav_footer("nav:finance")])
    if key == "stats_command":
        return "📈 <b>Статистика чата</b>\n\nВыполни /stats, чтобы получить текущую статистику.", _markup([_nav_footer("nav:stats")])
    return "Раздел не найден.", _markup([_nav_footer()])


HELP_TEXT = (
    "📚 <b>Optimist · справка</b>\n\n"
    "<b>Меню и режимы</b>\n"
    "/start, /menu — открыть меню\n"
    "/optimist, /pessimist, /humor, /noir, /genius, /mafioso — выбрать личность\n\n"
    "<b>Беседа</b>\n"
    "/summary [1/3/6/24] — резюме чата\n"
    "/missed [часы] — что пропущено\n"
    "/horoscope [знак] — гороскоп\n"
    "/topic Название — создать личную тему, если функция включена\n\n"
    "<b>Группа</b>\n"
    "/stats — статистика чата\n"
    "/quiet, /chatty, /ambient auto — личная активность в группе\n"
    "/awards — недельные награды · /social — социальная статистика\n\n"
    "<b>Финансы</b>\n"
    "/rates — курсы валют\n"
    "/alert BTC выше 100000 — создать ценовой алерт\n"
    "/alerts — мои алерты · /delalert НОМЕР — удалить алерт\n\n"
    "Настройки группы открываются через меню и доступны администраторам."
)


def install(app: Any, router: Any) -> None:
    if getattr(app, "_optimist_menu_installed", False):
        return
    app._optimist_menu_installed = True
    app.main_menu_keyboard = main_menu_keyboard
    app.HELP_TEXT = HELP_TEXT

    @router.callback_query(F.data.startswith("nav:"))
    async def open_navigation_page(call: CallbackQuery) -> None:
        key = call.data.split(":", 1)[1]
        text, markup = _page(app, key)
        try:
            await call.message.edit_text(text, reply_markup=markup)
        except Exception:
            await call.message.answer(text, reply_markup=markup)
        await call.answer()


async def install_commands(bot: Any, features: Any) -> None:
    """Replace the accumulated legacy command list with one curated global list."""
    commands = [
        BotCommand(command="start", description="Приветствие и главное меню"),
        BotCommand(command="menu", description="Открыть главное меню"),
        BotCommand(command="help", description="Справка по возможностям"),
        BotCommand(command="stats", description="Статистика текущего чата"),
        BotCommand(command="summary", description="Резюме беседы за период"),
        BotCommand(command="missed", description="Что пропущено за N часов"),
        BotCommand(command="horoscope", description="Гороскоп на сегодня"),
        BotCommand(command="rates", description="Курсы валют"),
        BotCommand(command="myrating", description="Мой рейтинг общения"),
        BotCommand(command="rating", description="Общий рейтинг чата"),
        BotCommand(command="analyze", description="Игровой анализ беседы"),
        BotCommand(command="optimist", description="Личность Оптимист"),
        BotCommand(command="pessimist", description="Личность Пессимист"),
        BotCommand(command="humor", description="Личность Юморист"),
        BotCommand(command="noir", description="Личность Optimist Noir"),
        BotCommand(command="genius", description="Анализ схем и пирамид"),
        BotCommand(command="mafioso", description="Ведущий Мафии"),
        BotCommand(command="quiet", description="Снизить личную активность"),
        BotCommand(command="chatty", description="Повысить личную активность"),
        BotCommand(command="ambient", description="Настроить личную активность"),
        BotCommand(command="awards", description="Награды группы за неделю"),
        BotCommand(command="social", description="Кто с кем чаще общается"),
        BotCommand(command="alert", description="Создать ценовой алерт BTC/USDT"),
        BotCommand(command="alerts", description="Мои активные ценовые алерты"),
        BotCommand(command="delalert", description="Удалить ценовой алерт"),
    ]
    # Feature handlers remain intact; expose their public commands without duplicates.
    seen = {item.command for item in commands}
    for item in getattr(features, "FEATURE_COMMANDS", []):
        if item.command not in seen and item.command not in {"awards_on", "awards_off"}:
            commands.append(item)
            seen.add(item.command)
    await bot.set_my_commands(commands)
