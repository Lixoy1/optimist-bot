#!/usr/bin/env python3
"""Group onboarding, rules and lightweight moderator tools for Optimist."""

from __future__ import annotations

import datetime as dt
import html
import re
import time
from typing import Any, Optional

from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    CallbackQuery,
    ChatPermissions,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

import optimist_bot_complete_final as app


group_admin_router = Router(name="optimist_group_admin")

DEFAULT_WELCOME_TEMPLATE = (
    "👋 {names}, добро пожаловать в {chat}!\n"
    "Осматривайтесь, знакомьтесь и вливайтесь в беседу. "
    "Если потеряетесь — спросите, здесь подскажут."
)
WELCOME_TEMPLATE_LIMIT = 1800
RULES_TEXT_LIMIT = 3500
WELCOME_HISTORY_LIMIT = 3000
WARNING_HISTORY_LIMIT = 30
ADMIN_CALL_COOLDOWN_SECONDS = 90
MAX_ADMIN_MENTIONS = 15
MAX_MUTE_SECONDS = 365 * 24 * 60 * 60

ADMIN_COMMANDS = [
    BotCommand(command="admin", description="Админ-панель группы"),
    BotCommand(command="welcome", description="Настройки приветствия"),
    BotCommand(command="welcome_on", description="Включить приветствия"),
    BotCommand(command="welcome_off", description="Выключить приветствия"),
    BotCommand(command="setwelcome", description="Изменить текст приветствия"),
    BotCommand(command="rules", description="Правила группы"),
    BotCommand(command="setrules", description="Установить правила (админ)"),
    BotCommand(command="delrules", description="Удалить правила (админ)"),
    BotCommand(command="admins", description="Список администраторов"),
    BotCommand(command="callmods", description="Позвать модераторов"),
    BotCommand(command="warn", description="Предупредить участника (reply)"),
    BotCommand(command="warns", description="Предупреждения участника (reply)"),
    BotCommand(command="unwarn", description="Снять последнее предупреждение (reply)"),
    BotCommand(command="mute", description="Ограничить участника (reply)"),
    BotCommand(command="unmute", description="Снять ограничение (reply)"),
    BotCommand(command="kick", description="Исключить участника (reply)"),
    BotCommand(command="ban", description="Заблокировать участника (reply)"),
    BotCommand(command="unban", description="Разблокировать по ID"),
    BotCommand(command="del", description="Удалить сообщение (reply)"),
]


def _is_group(message: types.Message) -> bool:
    chat_type = getattr(message.chat.type, "value", message.chat.type)
    return chat_type in {"group", "supergroup"}


def _settings(chat_id: int) -> dict[str, Any]:
    return app.chat_settings[str(chat_id)]


def _plain_command_args(message: types.Message) -> str:
    text = (message.text or "").strip()
    parts = text.split(maxsplit=1)
    return parts[1].strip() if len(parts) == 2 else ""


async def _require_group_admin(message: types.Message) -> bool:
    if not _is_group(message):
        await message.reply("Эта команда работает внутри группы.")
        return False
    if not await app.is_admin(message.chat.id, message.from_user.id):
        await message.reply("⚠️ Эта команда доступна только администраторам группы.")
        return False
    return True


def _display_user(user: types.User) -> str:
    return html.escape(user.full_name or user.username or str(user.id))


def render_welcome_template(
    template: str,
    members: list[types.User],
    chat_title: str,
    rules_text: str = "",
) -> str:
    """Render a plain-text admin template with safe Telegram HTML mentions."""
    safe_members = members[:20]
    mentions = [
        f'<a href="tg://user?id={int(member.id)}">{_display_user(member)}</a>'
        for member in safe_members
    ]
    first = safe_members[0] if safe_members else None
    username = (
        "@" + html.escape(first.username)
        if first and first.username
        else (_display_user(first) if first else "")
    )
    replacements = {
        "name": mentions[0] if mentions else "",
        "names": ", ".join(mentions),
        "username": username,
        "chat": html.escape(chat_title or "наш чат"),
        "count": str(len(members)),
        "rules": html.escape(rules_text or "Правила пока не опубликованы."),
    }
    rendered = html.escape(template, quote=False)
    for key, value in replacements.items():
        rendered = rendered.replace("{" + key + "}", value)
    return rendered[:4000]


def build_admin_panel_text(chat_id: int) -> str:
    settings = _settings(chat_id)
    enabled = bool(settings.get("welcome_enabled", False))
    template = settings.get("welcome_template") or DEFAULT_WELCOME_TEMPLATE
    rules = settings.get("rules_text") or ""
    return (
        "🛡 <b>Администрирование группы</b>\n\n"
        f"👋 Приветствие новых участников: <b>{'включено' if enabled else 'выключено'}</b>\n"
        f"📝 Шаблон: <b>{'свой' if settings.get('welcome_template') else 'стандартный'}</b>\n"
        f"📜 Правила: <b>{'заданы' if rules else 'не заданы'}</b>\n\n"
        "<b>Приветствие</b>\n"
        "/welcome_on · /welcome_off\n"
        "/setwelcome текст приветствия\n"
        "Переменные: {name}, {names}, {username}, {chat}, {count}, {rules}\n\n"
        "<b>Правила</b>\n"
        "/setrules текст или несколько строк\n"
        "/rules · /delrules\n\n"
        "<b>Модераторы</b>\n"
        "/admins · /callmods\n\n"
        "<b>Модерация</b>\n"
        "Ответь на сообщение командой /warn, /mute 30m, /unmute, /kick, /ban или /del.\n"
        "/warns и /unwarn тоже работают через Reply.\n"
        "/unban ID — снять блокировку по Telegram ID."
    )


def admin_panel_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    enabled = bool(_settings(chat_id).get("welcome_enabled", False))
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=("👋 Выключить приветствия" if enabled else "👋 Включить приветствия"),
            callback_data="group_admin_toggle_welcome",
        )],
        [
            InlineKeyboardButton(text="📜 Показать правила", callback_data="group_admin_rules"),
            InlineKeyboardButton(text="👀 Пример приветствия", callback_data="group_admin_preview"),
        ],
    ])


@group_admin_router.message(Command("admin"))
async def cmd_admin(message: types.Message):
    if not await _require_group_admin(message):
        return
    await message.reply(
        build_admin_panel_text(message.chat.id),
        reply_markup=admin_panel_keyboard(message.chat.id),
    )


@group_admin_router.callback_query(F.data.startswith("group_admin_"))
async def group_admin_callback(call: CallbackQuery):
    if not call.message or not _is_group(call.message):
        await call.answer("Панель доступна только в группе", show_alert=True)
        return
    if not await app.is_admin(call.message.chat.id, call.from_user.id):
        await call.answer("⚠️ Только для администраторов группы", show_alert=True)
        return

    chat_id = call.message.chat.id
    settings = _settings(chat_id)
    action = call.data.removeprefix("group_admin_")
    if action == "toggle_welcome":
        settings["welcome_enabled"] = not bool(settings.get("welcome_enabled", False))
        app.save_settings()
        await call.message.edit_text(
            build_admin_panel_text(chat_id),
            reply_markup=admin_panel_keyboard(chat_id),
        )
        await call.answer("Настройка сохранена")
        return
    if action == "rules":
        rules = settings.get("rules_text") or ""
        text = (
            "📜 <b>Правила группы</b>\n\n" + html.escape(rules)
            if rules else "📜 Правила ещё не заданы. Используй /setrules."
        )
        await call.message.answer(text)
        await call.answer()
        return
    if action == "preview":
        user = call.from_user
        template = settings.get("welcome_template") or DEFAULT_WELCOME_TEMPLATE
        preview = render_welcome_template(
            template, [user], call.message.chat.title or "наш чат",
            settings.get("rules_text", ""),
        )
        await call.message.answer("👋 <b>Предварительный просмотр:</b>\n\n" + preview)
        await call.answer()
        return
    await call.answer("Неизвестное действие", show_alert=True)


@group_admin_router.message(Command("welcome"))
async def cmd_welcome(message: types.Message):
    if not _is_group(message):
        await message.reply("Настройки приветствия доступны в группе через /admin.")
        return
    settings = _settings(message.chat.id)
    enabled = bool(settings.get("welcome_enabled", False))
    template = settings.get("welcome_template") or DEFAULT_WELCOME_TEMPLATE
    preview = render_welcome_template(
        template, [message.from_user], message.chat.title or "наш чат",
        settings.get("rules_text", ""),
    )
    await message.reply(
        "👋 <b>Приветствие новых участников</b>\n"
        f"Состояние: <b>{'включено' if enabled else 'выключено'}</b>\n\n"
        "<b>Текущий пример:</b>\n" + preview + "\n\n"
        "Переменные: {name}, {names}, {username}, {chat}, {count}, {rules}.\n"
        "Настроить: /admin"
    )


@group_admin_router.message(Command("welcome_on"))
async def cmd_welcome_on(message: types.Message):
    if not await _require_group_admin(message):
        return
    _settings(message.chat.id)["welcome_enabled"] = True
    app.save_settings()
    await message.reply("👋 Приветствие новых участников включено.")


@group_admin_router.message(Command("welcome_off"))
async def cmd_welcome_off(message: types.Message):
    if not await _require_group_admin(message):
        return
    _settings(message.chat.id)["welcome_enabled"] = False
    app.save_settings()
    await message.reply("👋 Автоматические приветствия выключены.")


@group_admin_router.message(Command("setwelcome"))
async def cmd_setwelcome(message: types.Message):
    if not await _require_group_admin(message):
        return
    template = _plain_command_args(message)
    if not template:
        await message.reply(
            "Укажи текст после команды. Например:\n"
            "<code>/setwelcome 👋 {names}, добро пожаловать в {chat}!</code>"
        )
        return
    if len(template) > WELCOME_TEMPLATE_LIMIT:
        await message.reply(f"Текст слишком длинный. Максимум {WELCOME_TEMPLATE_LIMIT} символов.")
        return
    _settings(message.chat.id)["welcome_template"] = template
    app.save_settings()
    await message.reply("✅ Шаблон сохранён. Проверь его через /welcome или /admin → пример приветствия.")


@group_admin_router.message(Command("rules"))
async def cmd_rules(message: types.Message):
    rules = _settings(message.chat.id).get("rules_text") or ""
    if not rules:
        await message.reply("📜 Правила ещё не опубликованы.")
        return
    await message.reply("📜 <b>Правила группы</b>\n\n" + html.escape(rules))


@group_admin_router.message(Command("setrules"))
async def cmd_setrules(message: types.Message):
    if not await _require_group_admin(message):
        return
    rules = _plain_command_args(message)
    if not rules:
        await message.reply("После /setrules добавь текст правил. Можно использовать несколько строк.")
        return
    if len(rules) > RULES_TEXT_LIMIT:
        await message.reply(f"Правила слишком длинные. Максимум {RULES_TEXT_LIMIT} символов.")
        return
    _settings(message.chat.id)["rules_text"] = rules
    app.save_settings()
    await message.reply("✅ Правила сохранены. Участники могут открыть их командой /rules.")


@group_admin_router.message(Command("delrules"))
async def cmd_delrules(message: types.Message):
    if not await _require_group_admin(message):
        return
    _settings(message.chat.id)["rules_text"] = ""
    app.save_settings()
    await message.reply("🗑 Правила удалены.")


async def greet_new_members(message: types.Message) -> bool:
    """Greet real human joins once per chat; never greet the bot itself."""
    settings = _settings(message.chat.id)
    new_members = list(message.new_chat_members or [])
    bot_was_added = any(app.BOT_ID and member.id == app.BOT_ID for member in new_members)
    if bot_was_added:
        await message.reply(
            "🤖 <b>Оптимист подключён!</b>\n"
            "Для приветствий новых участников: /admin → включить приветствия.\n"
            "Правила можно задать командой /setrules. Настройки меняют администраторы группы."
        )

    humans = [member for member in new_members if not member.is_bot]
    if not humans or not settings.get("welcome_enabled", False):
        return bot_was_added

    welcomed = settings.get("welcomed_member_ids", [])
    if not isinstance(welcomed, list):
        welcomed = []
    welcomed_ids = {int(uid) for uid in welcomed if str(uid).isdigit()}
    fresh = [member for member in humans if member.id not in welcomed_ids]
    if not fresh:
        return bot_was_added

    template = settings.get("welcome_template") or DEFAULT_WELCOME_TEMPLATE
    text = render_welcome_template(
        template,
        fresh,
        message.chat.title or "наш чат",
        settings.get("rules_text", ""),
    )
    try:
        await message.bot.send_message(
            message.chat.id,
            text,
            disable_web_page_preview=True,
            message_thread_id=message.message_thread_id,
        )
    except Exception as exc:
        app.logger.warning("Welcome send failed chat=%s: %s", message.chat.id, type(exc).__name__)
        return bot_was_added

    welcomed.extend(str(member.id) for member in fresh)
    settings["welcomed_member_ids"] = welcomed[-WELCOME_HISTORY_LIMIT:]
    app.save_settings()
    return True


@group_admin_router.message(F.new_chat_members)
async def on_new_chat_members(message: types.Message):
    if not _is_group(message):
        return
    await greet_new_members(message)


async def _admin_list(chat_id: int) -> list[Any]:
    admins = await app.bot.get_chat_administrators(chat_id)
    return [
        item.user for item in admins
        if getattr(item, "user", None) is not None
        and not getattr(item.user, "is_bot", False)
    ]


def _mention_user(user: types.User) -> str:
    return f'<a href="tg://user?id={int(user.id)}">{_display_user(user)}</a>'


@group_admin_router.message(Command("admins"))
async def cmd_admins(message: types.Message):
    if not _is_group(message):
        await message.reply("Список администраторов доступен в группе.")
        return
    try:
        admins = await _admin_list(message.chat.id)
    except Exception as exc:
        app.logger.warning("Get administrators failed: %s", type(exc).__name__)
        await message.reply("Не удалось получить список администраторов. Проверь права бота.")
        return
    if not admins:
        await message.reply("В этой группе не нашлось администраторов.")
        return
    lines = ["🛡 <b>Администраторы группы</b>"]
    for index, user in enumerate(admins[:50], 1):
        lines.append(f"{index}. {_mention_user(user)}")
    if len(admins) > 50:
        lines.append(f"…и ещё {len(admins) - 50}")
    await message.reply("\n".join(lines))


@group_admin_router.message(Command("callmods", "calladmins"))
async def cmd_callmods(message: types.Message):
    if not _is_group(message):
        await message.reply("Созвать модераторов можно только в группе.")
        return
    settings = _settings(message.chat.id)
    now = time.time()
    previous = float(settings.get("last_admin_call_ts", 0.0))
    if now - previous < ADMIN_CALL_COOLDOWN_SECONDS:
        remain = int(ADMIN_CALL_COOLDOWN_SECONDS - (now - previous))
        await message.reply(f"🔔 Модераторов уже звали недавно. Повтори через {remain} сек.")
        return
    try:
        admins = (await _admin_list(message.chat.id))[:MAX_ADMIN_MENTIONS]
    except Exception as exc:
        app.logger.warning("Admin call list failed: %s", type(exc).__name__)
        await message.reply("Не удалось получить список администраторов.")
        return
    if not admins:
        await message.reply("Не удалось найти администраторов для уведомления.")
        return
    settings["last_admin_call_ts"] = now
    app.save_settings()
    mentions = " ".join(_mention_user(user) for user in admins)
    await message.reply("🔔 <b>Нужна помощь модерации!</b>\n" + mentions)


async def _target_from_reply(message: types.Message) -> Optional[types.User]:
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Ответь командой на сообщение участника, которого нужно выбрать.")
        return None
    target = message.reply_to_message.from_user
    if target.is_bot:
        await message.reply("Команда предназначена для участников, а не для ботов.")
        return None
    if target.id == message.from_user.id:
        await message.reply("Саму себя модерировать не получится.")
        return None
    try:
        member = await app.bot.get_chat_member(message.chat.id, target.id)
    except Exception:
        await message.reply("Не удалось проверить статус участника. Действие отменено.")
        return None
    if member.status in {"creator", "administrator"}:
        await message.reply("Нельзя применять эту команду к владельцу или администратору группы.")
        return None
    return target


async def _require_restrict_rights(message: types.Message) -> bool:
    if not await _require_group_admin(message):
        return False
    try:
        bot_member = await app.bot.get_chat_member(message.chat.id, app.BOT_ID)
    except Exception:
        await message.reply("Не могу проверить права Optimist. Назначь бота администратором группы.")
        return False
    if bot_member.status == "creator":
        return True
    if bot_member.status != "administrator" or not getattr(bot_member, "can_restrict_members", False):
        await message.reply("У Optimist нет права «Блокировать участников». Выдай его в правах администратора.")
        return False
    return True


def _warn_store(chat_id: int) -> dict[str, list[dict[str, Any]]]:
    settings = _settings(chat_id)
    store = settings.setdefault("moderation_warnings", {})
    if not isinstance(store, dict):
        store = {}
        settings["moderation_warnings"] = store
    else:
        # Old or manually edited JSON must never make /warn crash.
        for user_id, records in list(store.items()):
            if not isinstance(records, list):
                store[user_id] = []
            else:
                store[user_id] = [
                    item for item in records[-WARNING_HISTORY_LIMIT:]
                    if isinstance(item, dict)
                ]
    return store


@group_admin_router.message(Command("warn"))
async def cmd_warn(message: types.Message):
    if not await _require_group_admin(message):
        return
    target = await _target_from_reply(message)
    if target is None:
        return
    reason = _plain_command_args(message) or "причина не указана"
    store = _warn_store(message.chat.id)
    items = store.setdefault(str(target.id), [])
    items.append({
        "name": target.full_name[:80],
        "reason": reason[:300],
        "admin": message.from_user.full_name[:80],
        "ts": int(time.time()),
    })
    store[str(target.id)] = items[-WARNING_HISTORY_LIMIT:]
    app.save_settings()
    await message.reply(
        f"⚠️ {_mention_user(target)}, предупреждение {len(store[str(target.id)])}/3.\n"
        f"Причина: {html.escape(reason[:300])}"
    )


@group_admin_router.message(Command("warns"))
async def cmd_warns(message: types.Message):
    if not await _require_group_admin(message):
        return
    if message.reply_to_message and message.reply_to_message.from_user:
        target_id = str(message.reply_to_message.from_user.id)
        target_name = _display_user(message.reply_to_message.from_user)
    else:
        target_id = str(message.from_user.id)
        target_name = _display_user(message.from_user)
    items = _warn_store(message.chat.id).get(target_id, [])
    if not items:
        await message.reply(f"✅ У {target_name} нет активных предупреждений.")
        return
    lines = [f"⚠️ <b>Предупреждения: {target_name}</b>"]
    for index, item in enumerate(items[-10:], 1):
        when = dt.datetime.fromtimestamp(int(item.get("ts", 0))).strftime("%d.%m %H:%M")
        lines.append(
            f"{index}. {html.escape(str(item.get('reason') or 'без причины'))} "
            f"<i>({html.escape(str(item.get('admin') or 'админ'))}, {when})</i>"
        )
    lines.append(f"Всего: <b>{len(items)}</b>")
    await message.reply("\n".join(lines))


@group_admin_router.message(Command("unwarn"))
async def cmd_unwarn(message: types.Message):
    if not await _require_group_admin(message):
        return
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Ответь командой на сообщение участника.")
        return
    target = message.reply_to_message.from_user
    store = _warn_store(message.chat.id)
    items = store.get(str(target.id), [])
    if not items:
        await message.reply("У этого участника нет предупреждений.")
        return
    items.pop()
    if not items:
        store.pop(str(target.id), None)
    app.save_settings()
    await message.reply(f"✅ Последнее предупреждение для {_mention_user(target)} снято.")


def parse_mute_duration(token: str) -> Optional[int]:
    match = re.fullmatch(r"(\d+)(s|m|h|d|с|м|ч|д)", (token or "").strip().lower())
    if not match:
        return None
    amount = int(match.group(1))
    multiplier = {
        "s": 1, "с": 1,
        "m": 60, "м": 60,
        "h": 3600, "ч": 3600,
        "d": 86400, "д": 86400,
    }[match.group(2)]
    seconds = amount * multiplier
    if seconds < 60 or seconds > MAX_MUTE_SECONDS:
        return None
    return seconds


def _mute_permissions(value: bool) -> ChatPermissions:
    return ChatPermissions(
        can_send_messages=value,
        can_send_audios=value,
        can_send_documents=value,
        can_send_photos=value,
        can_send_videos=value,
        can_send_video_notes=value,
        can_send_voice_notes=value,
        can_send_polls=value,
        can_send_other_messages=value,
        can_add_web_page_previews=value,
    )


@group_admin_router.message(Command("mute"))
async def cmd_mute(message: types.Message):
    if not await _require_restrict_rights(message):
        return
    target = await _target_from_reply(message)
    if target is None:
        return
    args = _plain_command_args(message)
    parts = args.split(maxsplit=1)
    duration = parse_mute_duration(parts[0]) if parts else 3600
    if duration is None:
        await message.reply("Формат: <code>/mute 30m причина</code>. Допустимо от 1 минуты до 365 дней.")
        return
    reason = parts[1] if len(parts) > 1 else "причина не указана"
    try:
        until_date = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=duration)
        await app.bot.restrict_chat_member(
            message.chat.id,
            target.id,
            permissions=_mute_permissions(False),
            until_date=until_date,
            use_independent_chat_permissions=True,
        )
    except Exception as exc:
        app.logger.warning("Mute failed chat=%s target=%s: %s", message.chat.id, target.id, type(exc).__name__)
        await message.reply("Не удалось ограничить участника. Проверь права Optimist на блокировку пользователей.")
        return
    minutes = max(1, duration // 60)
    await message.reply(
        f"🔇 {_mention_user(target)} ограничен на {minutes} мин.\n"
        f"Причина: {html.escape(reason[:300])}"
    )


@group_admin_router.message(Command("unmute"))
async def cmd_unmute(message: types.Message):
    if not await _require_restrict_rights(message):
        return
    target = await _target_from_reply(message)
    if target is None:
        return
    try:
        await app.bot.restrict_chat_member(
            message.chat.id,
            target.id,
            permissions=_mute_permissions(True),
            use_independent_chat_permissions=True,
        )
    except Exception as exc:
        app.logger.warning("Unmute failed chat=%s target=%s: %s", message.chat.id, target.id, type(exc).__name__)
        await message.reply("Не удалось снять ограничения. Проверь права Optimist.")
        return
    await message.reply(f"🔊 Ограничения для {_mention_user(target)} сняты.")


@group_admin_router.message(Command("ban"))
async def cmd_ban(message: types.Message):
    if not await _require_restrict_rights(message):
        return
    target = await _target_from_reply(message)
    if target is None:
        return
    reason = _plain_command_args(message) or "причина не указана"
    try:
        await app.bot.ban_chat_member(message.chat.id, target.id)
    except Exception as exc:
        app.logger.warning("Ban failed chat=%s target=%s: %s", message.chat.id, target.id, type(exc).__name__)
        await message.reply("Не удалось заблокировать участника. Проверь права Optimist.")
        return
    await message.reply(f"⛔ {_mention_user(target)} заблокирован. Причина: {html.escape(reason[:300])}")


@group_admin_router.message(Command("kick"))
async def cmd_kick(message: types.Message):
    if not await _require_restrict_rights(message):
        return
    target = await _target_from_reply(message)
    if target is None:
        return
    try:
        await app.bot.ban_chat_member(message.chat.id, target.id)
        await app.bot.unban_chat_member(message.chat.id, target.id, only_if_banned=True)
    except Exception as exc:
        app.logger.warning("Kick failed chat=%s target=%s: %s", message.chat.id, target.id, type(exc).__name__)
        await message.reply("Не удалось исключить участника. Проверь права Optimist.")
        return
    await message.reply(f"👢 {_mention_user(target)} исключён из группы.")


@group_admin_router.message(Command("unban"))
async def cmd_unban(message: types.Message):
    if not await _require_restrict_rights(message):
        return
    arg = _plain_command_args(message).split(maxsplit=1)
    if not arg or not arg[0].isdigit():
        await message.reply("Формат: <code>/unban 123456789</code> (Telegram ID участника).")
        return
    user_id = int(arg[0])
    try:
        target_member = await app.bot.get_chat_member(message.chat.id, user_id)
        if target_member.status in {"creator", "administrator"}:
            await message.reply("Этот пользователь уже администратор группы.")
            return
        await app.bot.unban_chat_member(message.chat.id, user_id, only_if_banned=True)
    except Exception as exc:
        app.logger.warning("Unban failed chat=%s target=%s: %s", message.chat.id, user_id, type(exc).__name__)
        await message.reply("Не удалось снять блокировку. Проверь ID и права Optimist.")
        return
    await message.reply(f"✅ Блокировка для ID <code>{user_id}</code> снята, если она была активна.")


@group_admin_router.message(Command("del"))
async def cmd_delete(message: types.Message):
    if not await _require_group_admin(message):
        return
    if not message.reply_to_message:
        await message.reply("Ответь на сообщение, которое нужно удалить: <code>/del</code>.")
        return
    try:
        bot_member = await app.bot.get_chat_member(message.chat.id, app.BOT_ID)
        if bot_member.status != "creator" and not getattr(bot_member, "can_delete_messages", False):
            await message.reply("У Optimist нет права удалять сообщения.")
            return
        await app.bot.delete_message(message.chat.id, message.reply_to_message.message_id)
        try:
            await message.delete()
        except Exception:
            pass
    except Exception as exc:
        app.logger.warning("Delete failed chat=%s: %s", message.chat.id, type(exc).__name__)
        await message.reply("Не удалось удалить сообщение. Возможно, нет нужных прав или оно слишком старое.")


__all__ = [
    "group_admin_router",
    "ADMIN_COMMANDS",
    "DEFAULT_WELCOME_TEMPLATE",
    "render_welcome_template",
    "parse_mute_duration",
    "greet_new_members",
]
