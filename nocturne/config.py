"""Configuration for the standalone NOCTURNE game bot."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int_ids(name: str) -> tuple[int, ...]:
    values = os.getenv(name, "").split(",")
    return tuple(int(value.strip()) for value in values if value.strip().isdigit())


@dataclass(frozen=True)
class Settings:
    telegram_token: str
    deepseek_api_key: str
    deepseek_base_url: str
    deepseek_chat_model: str
    deepseek_reasoning_model: str
    deepseek_vision_model: str
    openrouter_api_key: str
    openrouter_base_url: str
    openrouter_model: str
    openrouter_vision_model: str
    groq_api_key: str
    groq_fallback_model: str
    database_path: Path
    data_dir: Path
    assets_dir: Path
    context_messages: int
    max_image_bytes: int
    ambient_group_replies: bool
    listen_group_history: bool
    easter_eggs_in_groups: bool
    easter_eggs_enabled: bool
    polina_memory_enabled: bool
    private_memory_owner_ids: tuple[int, ...]
    sync_enabled: bool
    sync_on_start: bool
    sync_interval_hours: int
    admin_user_ids: tuple[int, ...]
    purge_inactive_group_history_on_start: bool = False
    tavily_api_key: str = ""
    web_search_enabled: bool = True
    web_search_max_results: int = 5
    web_search_cache_seconds: int = 900
    web_search_cooldown_seconds: int = 35
    core_v2_enabled: bool = False
    core_v2_auto_migrate: bool = False
    expert_validation_enabled: bool = True
    expert_repair_attempts: int = 1
    polina_chronicle_path: Path | None = None
    auto_translate_approved_guides: bool = True
    community_feeds_enabled: bool = True
    sticker_catalog_path: Path | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        root = Path(os.getenv("NOCTURNE_ROOT", ".")).resolve()
        data_dir = Path(os.getenv("NOCTURNE_DATA_DIR", str(root / "nocturne" / "data"))).expanduser()
        assets_dir = Path(os.getenv("NOCTURNE_ASSETS_DIR", str(root / "nocturne" / "assets"))).expanduser()
        database_path = Path(
            os.getenv("NOCTURNE_DATABASE_PATH", str(data_dir / "nocturne.sqlite3"))
        ).expanduser()
        return cls(
            telegram_token=os.getenv("NOCTURNE_BOT_TOKEN", "").strip(),
            deepseek_api_key=os.getenv("DEEPSEEK_API_KEY", "").strip(),
            deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://ai.starimg.ru/v1").strip().rstrip("/"),
            deepseek_chat_model=os.getenv(
                "NOCTURNE_DEEPSEEK_MODEL", "deepseek-v4.1-flash-1214"
            ).strip(),
            deepseek_reasoning_model=os.getenv(
                "NOCTURNE_DEEPSEEK_REASONING_MODEL", "deepseek-v4-pro-0813"
            ).strip(),
            deepseek_vision_model=os.getenv(
                "NOCTURNE_DEEPSEEK_VISION_MODEL", "deepseek-v4.1-flash-1214"
            ).strip(),
            openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
            openrouter_base_url=os.getenv(
                "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
            ).strip().rstrip("/"),
            openrouter_model=os.getenv("OPENROUTER_MODEL", "").strip(),
            openrouter_vision_model=os.getenv("OPENROUTER_VISION_MODEL", "").strip(),
            groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
            groq_fallback_model=os.getenv(
                "NOCTURNE_GROQ_FALLBACK_MODEL", "openai/gpt-oss-120b"
            ).strip(),
            database_path=database_path,
            data_dir=data_dir,
            assets_dir=assets_dir,
            context_messages=max(8, min(40, int(os.getenv("NOCTURNE_CONTEXT_MESSAGES", "18")))),
            max_image_bytes=max(256_000, int(os.getenv("NOCTURNE_MAX_IMAGE_BYTES", "8_000_000"))),
            ambient_group_replies=_bool("NOCTURNE_AMBIENT_GROUP_REPLIES", False),
            listen_group_history=_bool("NOCTURNE_LISTEN_GROUP_HISTORY", False),
            easter_eggs_in_groups=_bool("NOCTURNE_EASTER_EGGS_IN_GROUPS", True),
            easter_eggs_enabled=_bool("NOCTURNE_EASTER_EGGS_ENABLED", True),
            polina_memory_enabled=_bool("NOCTURNE_POLINA_MEMORY_ENABLED", False),
            purge_inactive_group_history_on_start=_bool("NOCTURNE_PURGE_INACTIVE_GROUP_HISTORY_ON_START", False),
            private_memory_owner_ids=_int_ids("NOCTURNE_PRIVATE_MEMORY_OWNER_IDS"),
            sync_enabled=_bool("NOCTURNE_SYNC_ENABLED", True),
            sync_on_start=_bool("NOCTURNE_SYNC_ON_START", True),
            sync_interval_hours=max(6, min(168, int(os.getenv("NOCTURNE_SYNC_INTERVAL_HOURS", "24")))),
            admin_user_ids=tuple(
                int(value.strip())
                for value in os.getenv("NOCTURNE_ADMIN_USER_IDS", "").split(",")
                if value.strip().isdigit()
            ),
            tavily_api_key=os.getenv("NOCTURNE_TAVILY_API_KEY", "").strip(),
            web_search_enabled=_bool("NOCTURNE_WEB_SEARCH_ENABLED", True),
            web_search_max_results=max(1, min(8, int(os.getenv("NOCTURNE_WEB_SEARCH_MAX_RESULTS", "5")))),
            web_search_cache_seconds=max(60, min(3600, int(os.getenv("NOCTURNE_WEB_SEARCH_CACHE_SECONDS", "900")))),
            web_search_cooldown_seconds=max(0, min(300, int(os.getenv("NOCTURNE_WEB_SEARCH_COOLDOWN_SECONDS", "35")))),
            core_v2_enabled=_bool("NOCTURNE_CORE_V2_ENABLED", False),
            core_v2_auto_migrate=_bool("NOCTURNE_CORE_V2_AUTO_MIGRATE", False),
            expert_validation_enabled=_bool("NOCTURNE_EXPERT_VALIDATION_ENABLED", True),
            expert_repair_attempts=max(0, min(1, int(os.getenv("NOCTURNE_EXPERT_REPAIR_ATTEMPTS", "1")))),
            polina_chronicle_path=Path(os.getenv(
                "NOCTURNE_POLINA_CHRONICLE_PATH",
                str(data_dir / "private_data" / "polina" / "chronicle.json"),
            )).expanduser(),
            auto_translate_approved_guides=_bool(
                "NOCTURNE_AUTO_TRANSLATE_APPROVED_GUIDES", True
            ),
            community_feeds_enabled=_bool("NOCTURNE_COMMUNITY_FEEDS_ENABLED", True),
            sticker_catalog_path=Path(os.getenv(
                "NOCTURNE_STICKER_CATALOG_PATH",
                "/opt/nocturne/data/stickers/nocturne_stickers.json",
            )).expanduser(),
        )

    def validate_for_startup(self) -> None:
        if self.polina_memory_enabled and not self.private_memory_owner_ids:
            raise RuntimeError(
                "NOCTURNE_POLINA_MEMORY_ENABLED requires NOCTURNE_PRIVATE_MEMORY_OWNER_IDS."
            )
        if not self.telegram_token:
            raise RuntimeError("NOCTURNE_BOT_TOKEN is required. Use a separate BotFather token.")
        if not self.deepseek_api_key and not self.openrouter_api_key and not self.groq_api_key:
            raise RuntimeError(
                "Configure DEEPSEEK_API_KEY, OPENROUTER_API_KEY or GROQ_API_KEY."
            )
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
