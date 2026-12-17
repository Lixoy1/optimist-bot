"""NOCTURNE Core v2: additive, evidence-aware structured game knowledge."""
from .adapter import CoreKnowledgeAdapter
from .catalog_ingest import import_local_catalog
from .events import (
    add_event_observation,
    event_stats,
    format_event_context,
    import_event_catalog,
    upsert_event_template,
)
from .fact_store import knowledge_stats
from .migrations import apply_core_schema, backup_connection, installed_schema_version

__all__ = [
    "CoreKnowledgeAdapter",
    "add_event_observation",
    "apply_core_schema",
    "backup_connection",
    "event_stats",
    "format_event_context",
    "import_event_catalog",
    "import_local_catalog",
    "installed_schema_version",
    "knowledge_stats",
    "upsert_event_template",
]
