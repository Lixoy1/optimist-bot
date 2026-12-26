import json
import os

os.environ.setdefault("TG_TOKEN", "123456789:" + "A" * 35)

from optimist_bot_complete_final import is_silence_command
from optimist_v3.memory_scopes import (
    MemoryAccessContext,
    MemoryFragment,
    select_authorized_memory,
)
from optimist_v3.personas import (
    PERSONAS,
    get_persona,
    resolve_persona_id,
)
from optimist_v3.prompt_builder import PromptRequest, build_messages


def _access(chat_type="group", chat_id=-100, user_id=7, owner_user_id=7, allow_owner_creative=False):
    return MemoryAccessContext(
        chat_id=chat_id,
        chat_type=chat_type,
        user_id=user_id,
        owner_user_id=owner_user_id,
        allow_owner_creative=allow_owner_creative,
    )


def test_persona_registry_contains_six_distinct_profiles():
    assert set(PERSONAS) == {
        "optimist",
        "pessimist",
        "humor",
        "mafia_host",
        "pyramid_specialist",
        "optimist_noir",
    }
    assert len({profile.system_identity for profile in PERSONAS.values()}) == 6


def test_legacy_persona_ids_resolve_without_losing_compatibility():
    assert resolve_persona_id("mafioso") == "mafia_host"
    assert resolve_persona_id("investor_genius") == "pyramid_specialist"
    assert get_persona("noir").id == "optimist_noir"
    assert resolve_persona_id("unknown-mode") == "optimist"


def test_group_context_never_includes_private_or_owner_creative_memory():
    fragments = [
        MemoryFragment("group_shared", "Обсуждение в этой группе", chat_id=-100),
        MemoryFragment("conversation_local", "История этой беседы", chat_id=-100),
        MemoryFragment("user_private", "Личная заметка владельца", user_id=7),
        MemoryFragment("owner_creative", "Черновик песни", user_id=7),
        MemoryFragment("group_shared", "Чужая группа", chat_id=-200),
    ]
    selected = select_authorized_memory(fragments, _access())
    assert [item.text for item in selected] == [
        "Обсуждение в этой группе",
        "История этой беседы",
    ]


def test_owner_creative_memory_is_private_owner_only_and_opt_in():
    fragment = MemoryFragment(
        "owner_creative",
        "Авторский куплет",
        user_id=7,
        source="creative_archive",
    )
    private_without_permission = select_authorized_memory(
        [fragment],
        _access(chat_type="private", chat_id=7, user_id=7),
    )
    owner_private = select_authorized_memory(
        [fragment],
        _access(
            chat_type="private",
            chat_id=7,
            user_id=7,
            owner_user_id=7,
            allow_owner_creative=True,
        ),
    )
    other_user_private = select_authorized_memory(
        [fragment],
        _access(
            chat_type="private",
            chat_id=8,
            user_id=8,
            owner_user_id=7,
            allow_owner_creative=True,
        ),
    )
    owner_in_group = select_authorized_memory(
        [fragment],
        _access(
            chat_type="group",
            chat_id=-100,
            user_id=7,
            owner_user_id=7,
            allow_owner_creative=True,
        ),
    )

    assert private_without_permission == ()
    assert [item.text for item in owner_private] == ["Авторский куплет"]
    assert other_user_private == ()
    assert owner_in_group == ()


def test_user_private_memory_only_appears_in_its_owners_private_chat():
    fragment = MemoryFragment("user_private", "Личная настройка", user_id=7)
    own_private = select_authorized_memory(
        [fragment],
        _access(chat_type="private", chat_id=7, user_id=7),
    )
    other_private = select_authorized_memory(
        [fragment],
        _access(chat_type="private", chat_id=8, user_id=8),
    )
    group = select_authorized_memory([fragment], _access())

    assert [item.text for item in own_private] == ["Личная настройка"]
    assert other_private == ()
    assert group == ()


def test_memory_budget_is_enforced_after_access_check():
    fragments = [
        MemoryFragment("group_shared", "12345", chat_id=-100),
        MemoryFragment("group_shared", "67890", chat_id=-100),
    ]
    selected = select_authorized_memory(fragments, _access(), max_chars=7)
    assert "".join(item.text for item in selected) == "1234567"


def test_prompt_builder_uses_persona_task_and_only_authorized_memory():
    request = PromptRequest(
        persona_id="optimist_noir",
        task_id="rhyme",
        current_text="Подбери рифму к строке",
        access=_access(
            chat_type="private",
            chat_id=7,
            user_id=7,
            owner_user_id=7,
            allow_owner_creative=True,
        ),
        memory_fragments=[
            MemoryFragment("owner_creative", "Текст моего черновика", user_id=7),
            MemoryFragment("group_shared", "Секрет чужой группы", chat_id=-200),
        ],
    )
    messages = build_messages(request)
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert "Optimist Noir" in messages[0]["content"]
    assert "ударений" in messages[0]["content"]
    payload = json.loads(messages[1]["content"])
    assert payload["current_message"] == "Подбери рифму к строке"
    assert payload["authorized_context_data"][0]["text"] == "Текст моего черновика"
    assert "Секрет чужой группы" not in messages[1]["content"]


def test_pyramid_and_mafia_task_contracts_are_explicit():
    pyramid = build_messages(
        PromptRequest(
            persona_id="investor_genius",
            task_id="pyramid_analysis",
            current_text="Проверь схему",
            access=_access(),
        )
    )
    mafia = build_messages(
        PromptRequest(
            persona_id="mafioso",
            task_id="mafia_narration",
            current_text="Начни ночь",
            access=_access(),
        )
    )
    assert "не обещай доход" in pyramid[0]["content"].lower()
    assert "не придумывай состояние партии" in mafia[0]["content"].lower()



def test_silence_parser_requires_an_explicit_command():
    assert is_silence_command("тихо")
    assert is_silence_command("Оптимист, помолчи на 15 минут")
    assert is_silence_command("молчи 30")
    assert not is_silence_command("почему все молчат?")
    assert not is_silence_command("в комнате тихо")
    assert not is_silence_command("мне нравится тихая музыка")
