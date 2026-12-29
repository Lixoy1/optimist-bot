import asyncio
from collections import defaultdict

import optimist_lore as lore


def _settings():
    return defaultdict(dict)


def test_polina_and_moon_cluster_can_trigger_a_veiled_callback():
    settings = _settings()
    reply = lore.maybe_reply(
        settings,
        -10001,
        7,
        "Полина… и луна сегодня красивая снова.",
        direct=True,
        now=1000,
        roll=lambda: 0.0,
        chooser=lambda pool: "memory_01",
    )

    assert reply == lore.REPLIES["memory_01"]
    state = settings["-10001"]["polina_lore"]["7"]
    assert state["last_ts"] == 1000
    assert state["recent_reply_ids"] == ["memory_01"]


def test_polina_lore_has_a_per_topic_cooldown_and_separate_topic_state():
    settings = _settings()
    kwargs = {
        "text": "Полина и зелёные глаза",
        "direct": True,
        "now": 2000,
        "roll": lambda: 0.0,
        "chooser": lambda pool: pool[0],
    }
    first = lore.maybe_reply(settings, -10002, 10, **kwargs)
    blocked_same_topic = lore.maybe_reply(settings, -10002, 10, **kwargs)
    other_topic = lore.maybe_reply(settings, -10002, 11, **kwargs)

    assert first
    assert blocked_same_topic is None
    assert other_topic


def test_polina_lore_avoids_repeating_recent_reply_variants():
    settings = _settings()
    first = lore.maybe_reply(
        settings, -10003, None, "Полина и луна", direct=True,
        now=3000, roll=lambda: 0.0, chooser=lambda pool: "moon_01",
    )
    second = lore.maybe_reply(
        settings, -10003, None, "Полина и луна", direct=True,
        now=3000 + lore.COOLDOWN_SECONDS + 1,
        roll=lambda: 0.0, chooser=lambda pool: pool[0],
    )

    assert first == lore.REPLIES["moon_01"]
    assert second is not None
    assert second != first


def test_isolated_keywords_do_not_fire_the_lore_routinely():
    assert lore.cue_strength("Сегодня яркая луна")[0] == 0
    assert lore.cue_strength("Banshee появилась")[0] == 0
    assert lore.cue_strength("Poison в обсуждении")[0] == 0
    assert lore.maybe_reply(
        _settings(), -10004, None, "Полина",
        direct=False, now=4000, roll=lambda: 0.9,
    ) is None


def test_game_context_blocks_poison_and_banshee_as_role_names():
    settings = _settings()
    reply = lore.maybe_reply(
        settings,
        -10005,
        2,
        "Poison и Banshee сегодня в партии мафии.",
        direct=True,
        now=5000,
        roll=lambda: 0.0,
    )
    assert reply is None
    assert not settings["-10005"].get("polina_lore")


def test_personal_lore_can_be_disabled_without_disabling_other_personality_features():
    settings = _settings()
    settings["-10006"]["polina_lore_enabled"] = False
    reply = lore.maybe_reply(
        settings,
        -10006,
        2,
        "Полина и зелёные глаза, помнишь?",
        direct=True,
        now=6000,
        roll=lambda: 0.0,
    )
    assert reply is None
    assert not settings["-10006"].get("polina_lore")
