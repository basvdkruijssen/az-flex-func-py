import json
import logging
from collections import defaultdict
from typing import Any

from azure.core.exceptions import ResourceExistsError
from azure.data.tables import TableServiceClient

import shared.config as config

logger = logging.getLogger(__name__)

# Max string length per Table Storage property (property limit is 64KB; 32KB leaves headroom).
_MAX_STRING_BYTES = 32_000
# Characters invalid in PartitionKey and RowKey.
_INVALID_KEY_CHARS = frozenset("/\\#?\t\n\r")

_service_client: TableServiceClient | None = None
_ensured_tables: set[str] = set()


def _get_service_client() -> TableServiceClient:
    global _service_client
    if _service_client is None:
        _service_client = TableServiceClient.from_connection_string(
            config.get_table_storage_connection()
        )
    return _service_client


def _ensure_table(table_name: str) -> None:
    """Create the table if it does not already exist (idempotent)."""
    if table_name in _ensured_tables:
        return
    try:
        _get_service_client().create_table(table_name)
        logger.info("Created table '%s'.", table_name)
    except ResourceExistsError:
        pass
    _ensured_tables.add(table_name)


def sanitize_key(value: str) -> str:
    """Return a safe Azure Table Storage PartitionKey or RowKey (max 1024 chars)."""
    cleaned = "".join(
        "_" if c in _INVALID_KEY_CHARS else c for c in str(value))
    return cleaned[:1024]


def _sanitize_entity(entity: dict[str, Any]) -> dict[str, Any]:
    """Coerce all entity property values to Table Storage-compatible types."""
    clean: dict[str, Any] = {}
    for key, value in entity.items():
        if value is None:
            clean[key] = ""
        elif isinstance(value, bool):
            # bool must be checked before int because bool is a subclass of int.
            clean[key] = value
        elif isinstance(value, (int, float)):
            clean[key] = value
        elif isinstance(value, str):
            clean[key] = value[:_MAX_STRING_BYTES]
        else:
            # Complex types (list, dict, etc.) are serialised to a JSON string.
            serialized = json.dumps(value, default=str)
            clean[key] = serialized[:_MAX_STRING_BYTES]
    return clean


def upsert_entities(table_name: str, entities: list[dict[str, Any]]) -> None:
    """Upsert a list of entities into Azure Table Storage.

    Entities must already have PartitionKey and RowKey set.
    Entities are grouped by PartitionKey (required for batch transactions) and
    submitted in chunks of up to 100 (Azure Table Storage batch limit).
    """
    if not entities:
        logger.info("No entities to upsert into '%s'.", table_name)
        return

    _ensure_table(table_name)
    table_client = _get_service_client().get_table_client(table_name)

    # Group by PartitionKey — all entities in a single transaction must share one partition.
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entity in entities:
        groups[entity["PartitionKey"]].append(_sanitize_entity(entity))

    total_upserted = 0
    for partition_key, partition_entities in groups.items():
        for i in range(0, len(partition_entities), 100):
            chunk = partition_entities[i: i + 100]
            operations = [
                ("upsert", entity, {"mode": "replace"}) for entity in chunk]
            table_client.submit_transaction(operations)
            total_upserted += len(chunk)
            logger.debug(
                "Upserted chunk of %d entities to '%s' (partition: %.40s…)",
                len(chunk),
                table_name,
                partition_key,
            )

    logger.info("Upserted %d entities into table '%s'.",
                total_upserted, table_name)
