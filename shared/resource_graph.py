import logging
from typing import Any

from azure.mgmt.resourcegraph import ResourceGraphClient
from azure.mgmt.resourcegraph.models import QueryRequest, QueryRequestOptions

from shared.auth import credential

logger = logging.getLogger(__name__)

# Module-level client singleton — reused across warm invocations.
_client: ResourceGraphClient | None = None


def _get_client() -> ResourceGraphClient:
    global _client
    if _client is None:
        _client = ResourceGraphClient(credential)
    return _client


def query_resource_graph(query: str, management_group_id: str) -> list[dict[str, Any]]:
    """Execute a KQL query against Azure Resource Graph scoped to a management group.

    Handles ARG pagination automatically via skipToken so all pages are returned as a
    single flat list. Uses objectArray result format for direct dict access.
    """
    client = _get_client()
    results: list[dict[str, Any]] = []
    skip_token: str | None = None

    while True:
        options = QueryRequestOptions(
            result_format="objectArray",
            **({"skip_token": skip_token} if skip_token else {}),
        )
        request = QueryRequest(
            query=query,
            management_groups=[management_group_id],
            options=options,
        )
        response = client.resources(request)

        page_data: list[dict[str, Any]] = (
            response.data if isinstance(response.data, list) else []
        )
        results.extend(page_data)
        logger.info(
            "ARG page fetched: %d rows (total so far: %d)", len(
                page_data), len(results)
        )

        skip_token = getattr(response, "skip_token", None)
        if not skip_token:
            break

    return results
