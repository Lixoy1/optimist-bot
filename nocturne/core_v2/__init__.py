"""NOCTURNE Core v2: additive, evidence-aware structured game knowledge."""
from .adapter import CoreKnowledgeAdapter
from .catalog_ingest import import_local_catalog
from .fact_store import knowledge_stats
from .migrations import apply_core_schema, backup_connection

__all__ = [
    "CoreKnowledgeAdapter",
    "apply_core_schema",
    "backup_connection",
    "import_local_catalog",
    "knowledge_stats",
]
