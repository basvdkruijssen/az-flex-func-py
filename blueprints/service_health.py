import logging

import azure.functions as func

from shared import config, resource_graph, table_storage

logger = logging.getLogger(__name__)

bp = func.Blueprint()

TABLE_NAME = "ServiceHealthEvents"

# Query active Service Health events (incidents, planned maintenance, advisories).
_QUERY = """
servicehealthresources
| where type =~ "microsoft.resourcehealth/events"
| project id, name, subscriptionId,
          eventType       = tostring(properties.EventType),
          status          = tostring(properties.Status),
          title           = tostring(properties.Title),
          summary         = tostring(properties.Summary),
          impactStartTime = tostring(properties.ImpactStartTime),
          impactedServices = tostring(properties.Impact)
""".strip()


def _to_entity(row: dict) -> dict:
    sub_id = str(row.get("subscriptionId", "global"))
    name = str(row.get("name", row.get("id", "unknown")))
    return {
        "PartitionKey": table_storage.sanitize_key(sub_id),
        "RowKey": table_storage.sanitize_key(name),
        "EventId": str(row.get("id", "")),
        "EventType": str(row.get("eventType", "")),
        "Status": str(row.get("status", "")),
        "Title": str(row.get("title", "")),
        "Summary": str(row.get("summary", "")),
        "ImpactStartTime": str(row.get("impactStartTime", "")),
        "ImpactedServices": str(row.get("impactedServices", "")),
        "SubscriptionId": sub_id,
    }


@bp.timer_trigger(
    schedule="%SERVICE_HEALTH_SCHEDULE%",
    arg_name="mytimer",
    run_on_startup=False,
)
def collect_service_health(mytimer: func.TimerRequest) -> None:
    if mytimer.past_due:
        logger.warning("collect_service_health timer is past due.")

    management_group_id = config.get_management_group_id()
    logger.info(
        "Collecting Service Health events for management group '%s'.", management_group_id
    )

    rows = resource_graph.query_resource_graph(_QUERY, management_group_id)
    logger.info("Retrieved %d service health event(s).", len(rows))

    entities = [_to_entity(row) for row in rows]
    table_storage.upsert_entities(TABLE_NAME, entities)
    logger.info("collect_service_health completed successfully.")
