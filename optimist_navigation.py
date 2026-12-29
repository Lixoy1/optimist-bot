"""Clean navigation and public command registry for Optimist Bot."""
from __future__ import annotations

from aiogram import F
from aiogram.types import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup


PUBLIC_COMMANDS = [
    BotCommand(command="start", description="Приветствие и главное меню"),
    BotCommand(command="menu", description="Открыть главное меню"),
    BotCommand(command="help", description="Справка по возможностям"),
    BotCommand(command="stats", description="Статистика текущего чата"),
    BotCommand(command="summary", description="Резюме обсуждения за период"),
    BotCommand(command="missed", description="Что пропущено за последние часы"),
    BotCommand(command="rates", description="Курсы валют и криптовалют"),
    BotCommand(command="myrating", description="Мой рейтинг общения"),
    BotCommand(command="rating", description="Общий рейтинг общения"),
    BotCommand(command="horoscope", description="Гороскоп на сегодня"),
    BotCommand(command="genius", description="Режим финансового аналитика"),
    BotCommand(command="noir", description="Режим Optimist Noir"),
    BotCommand(command="optimist", description="Режим Оптимиста"),
    BotCommand(command="pessimist", description="Режим Пессимиста"),
    BotCommand(command="humor", description="Режим Юмориста"),
    BotCommand(command="mafioso", description="Режим ведущего Мафии"),
    BotCommand(command="quiet", description="Меньше личных реплик в группе"),
    BotCommand(command="chatty", description="Больше личных реплик в группе"),
    BotCommand(command="ambient", description="Настроить личную активность"),
    BotCommand(command="topic", description="Создать отдельную тему диалога"),
    BotCommand(command="awards", description="Награды группы за неделю"),
    BotCommand(command="social", description="Статистика общения участников"),
    BotCommand(command="alert", description="Создать ценовой алерт BTC/USDT"),
    BotCommand(command="alerts", description="Мои активные ценовые алерты"),
    BotCommand(command="delalert", description="Удалить ценовой алерт"),
]

HELP_TEXT = (
    "📚 <b>Optimist · справка</b>\\n\\n"
    "🎭 <b>Личность</b>\\n"
    "/optimist · /pessimist · /humor · /noir\\n"
    "/mafioso · /genius — переключение характера.\\n\\n"
    "💬 <b>Общение</b>\\n"
    "/summary [1/3/6/24] — резюме чата; /missed [часы] — что пропущено.\\n"
    "/quiet и /chatty — личная активность в группе; /ambient auto — сброс настройки.\\n"
    "/topic Название — отдельная тема в личном диалоге.\\n\\n"
    "📊 <b>Статистика</b>\\n"
    "/stats — статистика чата; /myrating и /rating — рейтинги общения.\\n"
    "/social — кто с кем чаще общается; /awards — недельные награды.\\n\\n"
    "💰 <b>Финансы</b>\\n"
    "/rates — курсы; /alert, /alerts, /delalert — ценовые уведомления.\\n\\n"
    "🎨 <b>Творчество</b>\\n"
    "Напиши «нарисуй…» или «создай картинку…», чтобы запросить изображение.\\n\\n"
    "Настройки реакций, стикеров, активности и стиля общения находятся в /menu → Настройки.\\n"
    "В группе гарантированный повод для ответа — упоминание Optimist или ответ на его сообщение."
)


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_button("🎭 Личность", "optimist_nav:persona"),
         _button("⚙️ Настройки", "settings")],
        [_button("💬 Возможности", "optimist_nav:chat"),
         _button("📊 Статистика", "optimist_nav:stats")],
        [_button("💰 Финансы", "optimist_nav:finance")],
        [_button("❔ Справка", "help_menu"), _button("✖️ Закрыть", "close_menu")],
    ])


def _back() -> list[InlineKeyboardButton]:
    return [_button("‹ Назад", "back_to_menu"), _button("✖️ Закрыть", "close_menu")]


def install(app, router) -> None:
    """Replace the legacy flat menu and register compact category screens."""
    app.main_menu_keyboard = main_menu_keyboard
    app.HELP_TEXT = HELP_TEXT

    @router.callback_query(F.data == "optimist_nav:persona")
    async def persona_menu(call):
        await call.message.edit_text(
            "🎭 <b>Выбери личность Optimist</b>\\n\\n"
            "Режим влияет на манеру общения в этом чате. Настройки чата сохраняются отдельно.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [_button("😊 Оптимист", "mood_optimist"), _button("😔 Пессимист", "mood_pessimist")],
                [_button("🤣 Юморист", "mood_humor"), _button("🌒 Optimist Noir", "mood_optimist_noir")],
                [_button("📉 Спец по схемам", "mood_investor_genius"), _button("🕴️ Ведущий Мафии", "mood_mafioso")],
                _back(),
            ]),
        )
        await call.answer()

    @router.callback_query(F.data == "optimist_nav:chat")
    async def chat_menu(call):
        await call.message.edit_text(
            "💬 <b>Возможности общения</b>\\n\\n"
            "Резюме, пропущенные сообщения и личная активность в группе.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [_button("📝 Резюме чата", "summary_menu")],
                [_button("🤫 Личная тишина", "optimist_nav:quiet"),
                 _button("💬 Повысить активность", "optimist_nav:chatty")],
                _back(),
            ]),
        )
        await call.answer()

    @router.callback_query(F.data == "optimist_nav:quiet")
    async def quiet_hint(call):
        await call.answer("В группе используй /quiet. Сброс: /ambient auto.", show_alert=True)

    @router.callback_query(F.data == "optimist_nav:chatty")
    async def chatty_hint(call):
        await call.answer("В группе используй /chatty. Сброс: /ambient auto.", show_alert=True)

    @router.callback_query(F.data == "optimist_nav:stats")
    async def stats_menu(call):
        await call.message.edit_text(
            "📊 <b>Статистика и активность</b>\\n\\n"
            "Команды: /stats — статистика чата; /myrating — твой рейтинг; "
            "/rating — общий рейтинг; /social — связи участников; /awards — награды недели.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[_back()]),
        )
        await call.answer()

    @router.callback_query(F.data == "optimist_nav:finance")
    async def finance_menu(call):
        await call.message.edit_text(
            "💰 <b>Финансы и уведомления</b>\\n\\n"
            "/rates — курсы валют и криптовалют.\\n"
            "/alert BTCUSDT цена — создать ценовой алерт.\\n"
            "/alerts — список алертов; /delalert номер — удалить.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[_back()]),
        )
        await call.answer()
