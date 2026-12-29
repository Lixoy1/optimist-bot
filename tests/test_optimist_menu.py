from __future__ import annotations

import asyncio
from types import SimpleNamespace

import optimist_menu


def _callbacks(markup):
    return [
        button.callback_data
        for row in markup.inline_keyboard
        for button in row
    ]


def test_main_menu_is_section_based_and_keeps_existing_routes():
    callbacks = _callbacks(optimist_menu.main_menu_keyboard())
    assert callbacks == [
        "nav:personas", "settings",
        "nav:tools", "nav:stats",
        "nav:finance", "settings",
        "help_menu", "close_menu",
    ]


def test_persona_page_uses_existing_mood_callbacks():
    _, markup = optimist_menu._page(SimpleNamespace(), "personas")
    callbacks = _callbacks(markup)
    assert {
        "mood_optimist", "mood_pessimist", "mood_humor",
        "mood_optimist_noir", "mood_investor_genius", "mood_mafioso",
    }.issubset(set(callbacks))


def test_help_is_compact_and_does_not_advertise_private_diagnostics():
    assert "/rates" in optimist_menu.HELP_TEXT
    assert "/rate " not in optimist_menu.HELP_TEXT
    assert "/status" not in optimist_menu.HELP_TEXT
    assert "/diagnose" not in optimist_menu.HELP_TEXT


def test_public_command_list_replaces_legacy_duplicates():
    class FakeBot:
        commands = None

        async def set_my_commands(self, commands):
            self.commands = commands

    features = SimpleNamespace(FEATURE_COMMANDS=[
        optimist_menu.BotCommand(command="awards", description="Awards"),
        optimist_menu.BotCommand(command="awards_on", description="Enable"),
        optimist_menu.BotCommand(command="alerts", description="Alerts"),
        optimist_menu.BotCommand(command="custom", description="Custom"),
    ])
    bot = FakeBot()
    asyncio.run(optimist_menu.install_commands(bot, features))
    names = [item.command for item in bot.commands]
    assert len(names) == len(set(names))
    assert "rates" in names and "rate" not in names
    assert "status" not in names and "diagnose" not in names
    assert "memory" not in names and "topic" not in names
    assert "awards_on" not in names and "awards" in names
    assert "custom" in names
