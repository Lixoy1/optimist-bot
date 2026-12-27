#!/usr/bin/env python3
"""Compact, menu-first group administration for Optimist."""

from __future__ import annotations

import datetime as dt
import html
import time
from typing import Any, Optional

from aiogram import F, Router, types
from aiogram.types import (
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
PENDING_INPUT_TTL_SECONDS = 600

# No extra slash commands. The admin interface is opened from the existing /menu.
ADMIN_COMMANDS: list = []
_PENDING_INPUTS: dict[tuple[int, int], dict[str, Any]] = {}


def _is_group_chat(chat: Any) -> bool:
    chat_type = getattr(getattr(chat, "type", None), "value", getattr(chat, "type", None))
    return chat_type in {"group", "supergroup"}


def _settings(chat_id: int) -> dict[str, Any]:
    return app.chat_settings[str(chat_id)]


def _display_user(user: types.User) -> str:
    return html.escape(user.full_name or user.username or str(user.id))


def _mention_user(user: types.User) -> str:
    return f'<a href="tg://user?id={int(user.id)}">{_display_user(user)}</a>'


def render_welcome_template(
    template: str,
    members: list[types.User],
    chat_title: str,
    rules_text: str = "",
) -> str:
    """Render a plain-text template with safe Telegram HTML mentions."""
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


def _panel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="👋 Приветствие", callback_data="group_admin_welcome"),
            InlineKeyboardButton(text="📜 Правила", callback_data="group_admin_rules"),
        ],
        [
            InlineKeyboardButton(text="🛡 Модерация", callback_data="group_admin_moderation"),
            InlineKeyboardButton(text="👥 Администраторы", callback_data="group_admin_admins"),
        ],
        [
            InlineKeyboardButton(text="📊 Состояние", callback_data="optimist_status"),
            InlineKeyboardButton(text="🧪 Проверить AI", callback_data="optimist_diagnose"),
        ],
        [InlineKeyboardButton(text="📣 Позвать администраторов", callback_data="group_admin_call")],
        [InlineKeyboardButton(text="🔙 В главное меню", callback_data="group_admin_back_menu")],
    ])


def _welcome_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    enabled = bool(_settings(chat_id).get("welcome_enabled", False))
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=("🔕 Выключить приветствие" if enabled else "🔔 Включить приветствие"),
            callback_data="group_admin_toggle_welcome",
        )],
        [InlineKeyboardButton(text="✏️ Изменить текст", callback_data="group_admin_edit_welcome")],
        [InlineKeyboardButton(text="↩️ Вернуть стандартный текст", callback_data="group_admin_reset_welcome")],
        [InlineKeyboardButton(text="👀 Предпросмотр", callback_data="group_admin_preview_welcome")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="group_admin_open")],
    ])


def _rules_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Изменить правила", callback_data="group_admin_edit_rules")],
        [InlineKeyboardButton(text="🗑 Очистить правила", callback_data="group_admin_clear_rules")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="group_admin_open")],
    ])


def _moderation_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⚠️ Предупредить", callback_data="group_admin_mod_warn"),
            InlineKeyboardButton(text="🔇 Мут 1 час", callback_data="group_admin_mod_mute_3600"),
        ],
        [
            InlineKeyboardButton(text="🔇 Мут 1 день", callback_data="group_admin_mod_mute_86400"),
            InlineKeyboardButton(text="🔊 Снять мут", callback_data="group_admin_mod_unmute"),
        ],
        [
            InlineKeyboardButton(text="👢 Исключить", callback_data="group_admin_mod_kick"),
            InlineKeyboardButton(text="⛔ Заблокировать", callback_data="group_admin_mod_ban"),
        ],
        [InlineKeyboardButton(text="🗑 Удалить сообщение", callback_data="group_admin_mod_delete")],
        [InlineKeyboardButton(text="🔓 Снять блокировку", callback_data="group_admin_unban_input")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="group_admin_open")],
    ])


def _set_pending(chat_id: int, user_id: int, **state: Any) -> None:
    _PENDING_INPUTS[(int(chat_id), int(user_id))] = {
        **state,
        "expires_at": time.monotonic() + PENDING_INPUT_TTL_SECONDS,
    }


def _get_pending(chat_id: int, user_id: int) -> Optional[dict[str, Any]]:
    key = (int(chat_id), int(user_id))
    state = _PENDING_INPUTS.get(key)
    if not state:
        return None
    if float(state.get("expires_at", 0)) <= time.monotonic():
        _PENDING_INPUTS.pop(key, None)
        return None
    return state


def _has_pending_text(message: types.Message) -> bool:
    return bool(
        message.from_user
        and _is_group_chat(message.chat)
        and (state := _get_pending(message.chat.id, message.from_user.id))
        and state.get("kind") == "text"
        and message.text
    )


def _has_pending_moderation_reply(message: types.Message) -> bool:
    return bool(
        message.from_user
        and message.reply_to_message
        and _is_group_chat(message.chat)
        and (state := _get_pending(message.chat.id, message.from_user.id))
        and state.get("kind") == "moderation"
    )


async def _is_admin_callback(call: CallbackQuery) -> bool:
    if not call.message or not _is_group_chat(call.message.chat):
        await call.answer("Администрирование доступно в группе.", show_alert=True)
        return False
    if not await app.is_admin(call.message.chat.id, call.from_user.id):
        await call.answer("Эти настройки доступны только администраторам.", show_alert=True)
        return False
    return True


async def _is_admin_message(message: types.Message) -> bool:
    if not _is_group_chat(message.chat) or not message.from_user:
        return False
    return await app.is_admin(message.chat.id, message.from_user.id)


async def _edit(call: CallbackQuery, text: str, markup: Optional[InlineKeyboardMarkup] = None) -> None:
    if call.message:
        await call.message.edit_text(text, reply_markup=markup)
    await call.answer()


def _panel_text(chat_id: int) -> str:
    settings = _settings(chat_id)
    welcome = "включено" if settings.get("welcome_enabled", False) else "выключено"
    rules = "заданы" if (settings.get("rules_text") or "").strip() else "не заданы"
    return (
        "🛡 <b>Управление группой</b>\n\n"
        f"👋 Приветствие новых участников: <b>{welcome}</b>\n"
        f"📜 Правила: <b>{rules}</b>\n\n"
        "Выберите нужный раздел. Настройки группы, состояние бота и проверка AI собраны здесь."
    )


def _welcome_text(chat_id: int) -> str:
    settings = _settings(chat_id)
    enabled = bool(settings.get("welcome_enabled", False))
    template = settings.get("welcome_template") or DEFAULT_WELCOME_TEMPLATE
    preview = html.escape(template[:1400])
    return (
        "👋 <b>Приветствие новых участников</b>\n\n"
        f"Состояние: <b>{'включено' if enabled else 'выключено'}</b>\n\n"
        "<b>Текущий текст:</b>\n"
        f"<i>{preview}</i>\n\n"
        "Можно использовать: {name}, {names}, {username}, {chat}, {count}, {rules}."
    )


def _rules_text(chat_id: int) -> str:
    rules = (_settings(chat_id).get("rules_text") or "").strip()
    if not rules:
        return "📜 <b>Правила группы</b>\n\nПока не заданы."
    return "📜 <b>Правила группы</b>\n\n" + html.escape(rules[:3500])


@group_admin_router.callback_query(F.data == "group_admin_public_rules")
async def show_public_rules(call: CallbackQuery):
    if not call.message or not _is_group_chat(call.message.chat):
        await call.answer("Правила доступны в группах.", show_alert=True)
        return
    await call.message.answer(_rules_text(call.message.chat.id))
    await call.answer()


@group_admin_router.callback_query(F.data.startswith("group_admin_"))
async def group_admin_callback(call: CallbackQuery):
    if call.data == "group_admin_public_rules":
        return
    if call.data == "group_admin_cancel_pending":
        if not await _is_admin_callback(call):
            return
        if call.message:
            _PENDING_INPUTS.pop((call.message.chat.id, call.from_user.id), None)
            await call.message.edit_text(
                _panel_text(call.message.chat.id),
                reply_markup=_panel_keyboard(),
            )
        await call.answer("Отменено")
        return
    if not await _is_admin_callback(call):
        return

    chat_id = call.message.chat.id
    action = call.data.removeprefix("group_admin_")
    settings = _settings(chat_id)

    if action in {"open", "back_menu"}:
        if action == "back_menu":
            from optimist_bot_complete_final import main_menu_keyboard
            await _edit(call, "🎭 <b>Меню Оптимиста</b>", main_menu_keyboard(call.message.chat.type))
        else:
            await _edit(call, _panel_text(chat_id), _panel_keyboard())
        return

    if action == "welcome":
        await _edit(call, _welcome_text(chat_id), _welcome_keyboard(chat_id))
        return

    if action == "toggle_welcome":
        settings["welcome_enabled"] = not bool(settings.get("welcome_enabled", False))
        app.save_settings()
        await _edit(call, _welcome_text(chat_id), _welcome_keyboard(chat_id))
        return

    if action == "edit_welcome":
        _set_pending(chat_id, call.from_user.id, kind="text", field="welcome_template")
        await _edit(
            call,
            "✏️ <b>Новое приветствие</b>\n\n"
            "Отправьте следующим сообщением текст приветствия. "
            "Переменные: {name}, {names}, {username}, {chat}, {count}, {rules}.\n"
            "Можно отменить кнопкой ниже.",
            InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="✖️ Отмена", callback_data="group_admin_cancel_pending")
            ]]),
        )
        return

    if action == "reset_welcome":
        settings["welcome_template"] = ""
        app.save_settings()
        await _edit(call, _welcome_text(chat_id), _welcome_keyboard(chat_id))
        return

    if action == "preview_welcome":
        template = settings.get("welcome_template") or DEFAULT_WELCOME_TEMPLATE
        preview = render_welcome_template(
            template, [call.from_user], call.message.chat.title or "наш чат",
            settings.get("rules_text", ""),
        )
        await call.message.answer("👀 <b>Предпросмотр:</b>\n\n" + preview)
        await call.answer()
        return

    if action == "rules":
        await _edit(call, _rules_text(chat_id), _rules_keyboard())
        return

    if action == "edit_rules":
        _set_pending(chat_id, call.from_user.id, kind="text", field="rules_text")
        await _edit(
            call,
            "✏️ <b>Новые правила группы</b>\n\n"
            "Отправьте следующим сообщением текст правил. Это заменит текущий вариант.",
            InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="✖️ Отмена", callback_data="group_admin_cancel_pending")
            ]]),
        )
        return

    if action == "clear_rules":
        settings["rules_text"] = ""
        app.save_settings()
        await _edit(call, _rules_text(chat_id), _rules_keyboard())
        return

    if action == "moderation":
        await _edit(
            call,
            "🛡 <b>Модерация</b>\n\n"
            "Выберите действие. Затем ответьте на сообщение участника, к которому его применить.",
            _moderation_keyboard(),
        )
        return

    if action.startswith("mod_"):
        mod_action = action.removeprefix("mod_")
        state: dict[str, Any] = {"kind": "moderation", "action": mod_action}
        if mod_action.startswith("mute_"):
            state["duration"] = int(mod_action.removeprefix("mute_"))
        _set_pending(chat_id, call.from_user.id, **state)
        action_names = {
            "warn": "предупреждение",
            "mute_3600": "мут на 1 час",
            "mute_86400": "мут на 1 день",
            "unmute": "снятие мута",
            "kick": "исключение из группы",
            "ban": "блокировку",
            "delete": "удаление сообщения",
        }
        await _edit(
            call,
            f"Выбрано: <b>{action_names.get(mod_action, 'действие')}</b>.\n\n"
            "Теперь ответьте на сообщение участника. Действие будет применено к нему.",
            InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="✖️ Отмена", callback_data="group_admin_cancel_pending")
            ]]),
        )
        return

    if action == "unban_input":
        _set_pending(chat_id, call.from_user.id, kind="text", field="unban_id")
        await _edit(
            call,
            "🔓 <b>Снять блокировку</b>\n\nОтправьте Telegram ID участника.",
            InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="✖️ Отмена", callback_data="group_admin_cancel_pending")
            ]]),
        )
        return

    if action == "admins":
        try:
            admins = await _admin_list(chat_id)
        except Exception as exc:
            app.logger.warning("Get administrators failed: %s", type(exc).__name__)
            await _edit(call, "Не удалось получить список администраторов. Проверьте права бота.", _panel_keyboard())
            return
        lines = ["👥 <b>Администраторы группы</b>"]
        lines.extend(f"{i}. {_mention_user(user)}" for i, user in enumerate(admins[:40], 1))
        if not admins:
            lines.append("Список пуст.")
        await _edit(
            call,
            "\n".join(lines),
            InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="🔙 Назад", callback_data="group_admin_open")
            ]]),
        )
        return

    if action == "call":
        now = time.time()
        previous = float(settings.get("last_admin_call_ts", 0.0))
        if now - previous < ADMIN_CALL_COOLDOWN_SECONDS:
            remain = int(ADMIN_CALL_COOLDOWN_SECONDS - (now - previous))
            await call.answer(f"Администраторов уже звали. Подождите {remain} сек.", show_alert=True)
            return
        try:
            admins = (await _admin_list(chat_id))[:MAX_ADMIN_MENTIONS]
        except Exception as exc:
            app.logger.warning("Admin call list failed: %s", type(exc).__name__)
            await call.answer("Не удалось получить список администраторов.", show_alert=True)
            return
        if not admins:
            await call.answer("Не удалось найти администраторов.", show_alert=True)
            return
        settings["last_admin_call_ts"] = now
        app.save_settings()
        mentions = " ".join(_mention_user(user) for user in admins)
        await call.message.answer("📣 <b>Администраторам нужна помощь!</b>\n" + mentions)
        await call.answer("Администраторы уведомлены")
        return

    await call.answer("Неизвестное действие", show_alert=True)


@group_admin_router.message(_has_pending_text)
async def consume_admin_text(message: types.Message):
    if not await _is_admin_message(message):
        return
    state = _get_pending(message.chat.id, message.from_user.id)
    if not state or state.get("kind") != "text":
        return
    action = state.get("field")
    value = (message.text or "").strip()
    if value.startswith("/"):
        await message.reply("Отправьте обычный текст, без команды. Или отмените действие кнопкой.")
        return
    if action == "unban_id":
        _PENDING_INPUTS.pop((message.chat.id, message.from_user.id), None)
        if not value.isdigit():
            await message.reply("Нужен числовой Telegram ID. Откройте раздел модерации и повторите.")
            return
        if not await _require_restrict_rights(message):
            return
        user_id = int(value)
        try:
            member = await app.bot.get_chat_member(message.chat.id, user_id)
            if member.status in {"creator", "administrator"}:
                await message.reply("Нельзя менять статус владельца или администратора.")
                return
            await app.bot.unban_chat_member(message.chat.id, user_id, only_if_banned=True)
        except Exception as exc:
            app.logger.warning("Unban failed chat=%s target=%s: %s", message.chat.id, user_id, type(exc).__name__)
            await message.reply("Не удалось снять блокировку. Проверьте ID и права Optimist.")
            return
        await message.reply("✅ Блокировка снята, если она была активна.")
        return

    limit = WELCOME_TEMPLATE_LIMIT if action == "welcome_template" else RULES_TEXT_LIMIT
    if not value:
        await message.reply("Пустой текст не сохранён. Откройте раздел и попробуйте ещё раз.")
        _PENDING_INPUTS.pop((message.chat.id, message.from_user.id), None)
        return
    if len(value) > limit:
        await message.reply(f"Текст слишком длинный. Максимум {limit} символов.")
        return
    if action not in {"welcome_template", "rules_text"}:
        _PENDING_INPUTS.pop((message.chat.id, message.from_user.id), None)
        return
    _settings(message.chat.id)[action] = value
    _PENDING_INPUTS.pop((message.chat.id, message.from_user.id), None)
    app.save_settings()
    await message.reply("✅ Сохранено.")


async def _admin_list(chat_id: int) -> list[Any]:
    admins = await app.bot.get_chat_administrators(chat_id)
    return [
        item.user for item in admins
        if getattr(item, "user", None) is not None
        and not getattr(item.user, "is_bot", False)
    ]


async def _target_from_reply(message: types.Message) -> Optional[types.User]:
    target = message.reply_to_message.from_user if message.reply_to_message else None
    if target is None:
        await message.reply("Ответьте на сообщение конкретного участника.")
        return None
    if target.is_bot or target.id == message.from_user.id:
        await message.reply("Это действие нельзя применить к боту или к самому себе.")
        return None
    try:
        member = await app.bot.get_chat_member(message.chat.id, target.id)
    except Exception:
        await message.reply("Не удалось проверить статус участника. Действие отменено.")
        return None
    if member.status in {"creator", "administrator"}:
        await message.reply("Нельзя применять это действие к владельцу или администратору.")
        return None
    return target


async def _require_restrict_rights(message: types.Message) -> bool:
    if not await _is_admin_message(message):
        await message.reply("Это действие доступно только администраторам группы.")
        return False
    try:
        bot_member = await app.bot.get_chat_member(message.chat.id, app.BOT_ID)
    except Exception:
        await message.reply("Не удалось проверить права Optimist.")
        return False
    if bot_member.status == "creator":
        return True
    if bot_member.status != "administrator" or not getattr(bot_member, "can_restrict_members", False):
        await message.reply("У Optimist нет права блокировать участников.")
        return False
    return True


def _warn_store(chat_id: int) -> dict[str, list[dict[str, Any]]]:
    store = _settings(chat_id).setdefault("moderation_warnings", {})
    if not isinstance(store, dict):
        store = {}
        _settings(chat_id)["moderation_warnings"] = store
    else:
        for user_id, records in list(store.items()):
            if not isinstance(records, list):
                store[user_id] = []
            else:
                store[user_id] = [
                    item for item in records[-WARNING_HISTORY_LIMIT:]
                    if isinstance(item, dict)
                ]
    return store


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


async def _restore_default_permissions(chat_id: int, user_id: int) -> bool:
    """Restore the group's configured default permissions, never a broader set."""
    chat = await app.bot.get_chat(chat_id)
    permissions = getattr(chat, "permissions", None)
    if permissions is None:
        return False
    await app.bot.restrict_chat_member(
        chat_id,
        user_id,
        permissions=permissions,
        use_independent_chat_permissions=True,
    )
    return True


@group_admin_router.message(_has_pending_moderation_reply)
async def consume_moderation_reply(message: types.Message):
    if not await _is_admin_message(message):
        return
    state = _get_pending(message.chat.id, message.from_user.id)
    if not state or state.get("kind") != "moderation":
        return
    _PENDING_INPUTS.pop((message.chat.id, message.from_user.id), None)
    action = str(state.get("action") or "")
    if action == "delete":
        try:
            bot_member = await app.bot.get_chat_member(message.chat.id, app.BOT_ID)
            if bot_member.status != "creator" and not getattr(bot_member, "can_delete_messages", False):
                await message.reply("У Optimist нет права удалять сообщения.")
                return
            await app.bot.delete_message(message.chat.id, message.reply_to_message.message_id)
            await message.reply("🗑 Сообщение удалено.")
        except Exception as exc:
            app.logger.warning("Delete failed chat=%s: %s", message.chat.id, type(exc).__name__)
            await message.reply("Не удалось удалить сообщение. Проверьте права Optimist.")
        return

    target = await _target_from_reply(message)
    if target is None:
        return

    if action == "warn":
        records = _warn_store(message.chat.id).setdefault(str(target.id), [])
        records.append({
            "name": target.full_name[:80],
            "reason": "предупреждение администрации",
            "admin": message.from_user.full_name[:80],
            "ts": int(time.time()),
        })
        _warn_store(message.chat.id)[str(target.id)] = records[-WARNING_HISTORY_LIMIT:]
        app.save_settings()
        await message.reply(f"⚠️ {_mention_user(target)}, вы получили предупреждение.")
        return

    if action in {"kick", "ban", "mute_3600", "mute_86400", "unmute"}:
        if not await _require_restrict_rights(message):
            return
        try:
            if action == "kick":
                await app.bot.ban_chat_member(message.chat.id, target.id)
                await app.bot.unban_chat_member(message.chat.id, target.id, only_if_banned=True)
                reply = f"👢 {_mention_user(target)} исключён из группы."
            elif action == "ban":
                await app.bot.ban_chat_member(message.chat.id, target.id)
                reply = f"⛔ {_mention_user(target)} заблокирован."
            elif action == "unmute":
                restored = await _restore_default_permissions(message.chat.id, target.id)
                if not restored:
                    await message.reply(
                        "Не удалось получить стандартные разрешения группы. Мут не снят, чтобы случайно не выдать лишние права."
                    )
                    return
                reply = f"🔊 Стандартные ограничения группы восстановлены для {_mention_user(target)}."
            else:
                duration = int(state.get("duration") or 3600)
                until_date = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=duration)
                await app.bot.restrict_chat_member(
                    message.chat.id,
                    target.id,
                    permissions=_mute_permissions(False),
                    until_date=until_date,
                    use_independent_chat_permissions=True,
                )
                reply = f"🔇 {_mention_user(target)} ограничен на {duration // 3600} ч."
        except Exception as exc:
            app.logger.warning(
                "Moderation action failed chat=%s target=%s action=%s: %s",
                message.chat.id, target.id, action, type(exc).__name__,
            )
            await message.reply("Не удалось выполнить действие. Проверьте права Optimist.")
            return
        await message.reply(reply)
        return


async def greet_new_members(message: types.Message) -> bool:
    """Greet real human joins once per chat; never greet the bot itself."""
    settings = _settings(message.chat.id)
    new_members = list(message.new_chat_members or [])
    bot_was_added = any(app.BOT_ID and member.id == app.BOT_ID for member in new_members)
    if bot_was_added:
        await message.reply(
            "🤖 <b>Оптимист подключён!</b>\n"
            "Откройте /menu → 🛡 Админка, чтобы настроить приветствие и правила группы."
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
        template, fresh, message.chat.title or "наш чат", settings.get("rules_text", "")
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
    if _is_group_chat(message.chat):
        await greet_new_members(message)


__all__ = [
    "group_admin_router",
    "ADMIN_COMMANDS",
    "DEFAULT_WELCOME_TEMPLATE",
    "render_welcome_template",
    "greet_new_members",
]
