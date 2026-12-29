from optimist_navigation import HELP_TEXT, PUBLIC_COMMANDS, main_menu_keyboard


def test_public_command_catalog_is_unique_and_curated():
    names = [item.command for item in PUBLIC_COMMANDS]
    assert len(names) == len(set(names))
    assert {"start", "menu", "help", "stats", "rates", "noir", "genius"} <= set(names)
    assert not ({"status", "diagnose", "memory", "rate"} & set(names))


def test_main_menu_has_categories_not_a_flat_command_dump():
    rows = main_menu_keyboard().inline_keyboard
    callbacks = {
        button.callback_data
        for row in rows
        for button in row
    }
    assert {
        "optimist_nav:persona",
        "settings",
        "optimist_nav:chat",
        "optimist_nav:stats",
        "optimist_nav:finance",
        "help_menu",
        "close_menu",
    } <= callbacks
    assert len(rows) <= 4


def test_help_is_grouped_and_uses_one_rates_command():
    assert "🎭 <b>Личность</b>" in HELP_TEXT
    assert "📊 <b>Статистика</b>" in HELP_TEXT
    assert "/rates —" in HELP_TEXT
    assert "/rate " not in HELP_TEXT
    assert "/diagnose" not in HELP_TEXT
