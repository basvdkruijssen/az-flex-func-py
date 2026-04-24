import logging

import azure.functions as func

from shared import config, resource_graph, table_storage

logger = logging.getLogger(__name__)

bp = func.Blueprint()

TABLE_NAME = "MonitorAlerts"

# Query all currently-fired Azure Monitor alerts across the management group.
_QUERY = """
alertsmanagementresources
| where type =~ "microsoft.alertsmanagement/alerts"
| where properties.essentials.monitorCondition =~ "Fired"
| project id, name, subscriptionId, resourceGroup,
          alertRule      = tostring(properties.essentials.alertRule),
          severity       = tostring(properties.essentials.severity),
          status         = tostring(properties.essentials.alertState),
          description    = tostring(properties.essentials.description),
          firedTime      = tostring(properties.essentials.startDateTime),
          targetResource = tostring(properties.essentials.targetResource)
""".strip()


def _to_entity(row: dict) -> dict:
    sub_id = str(row.get("subscriptionId", "unknown"))
    name = str(row.get("name", row.get("id", "unknown")))
    return {
        "PartitionKey": table_storage.sanitize_key(sub_id),
        "RowKey": table_storage.sanitize_key(name),
        "AlertId": str(row.get("id", "")),
        "AlertRule": str(row.get("alertRule", "")),
        "Severity": str(row.get("severity", "")),
        "Status": str(row.get("status", "")),
        "Description": str(row.get("description", "")),
        "FiredTime": str(row.get("firedTime", "")),
        "TargetResource": str(row.get("targetResource", "")),
        "ResourceGroup": str(row.get("resourceGroup", "")),
        "SubscriptionId": sub_id,
    }


@bp.timer_trigger(
    schedule="%MONITOR_ALERTS_SCHEDULE%",
    arg_name="mytimer",
    run_on_startup=False,
)
def collect_monitor_alerts(mytimer: func.TimerRequest) -> None:
    if mytimer.past_due:
        logger.warning("collect_monitor_alerts timer is past due.")

    management_group_id = config.get_management_group_id()
    logger.info(
        "Collecting Azure Monitor alerts for management group '%s'.", management_group_id
    )

    rows = resource_graph.query_resource_graph(_QUERY, management_group_id)
    logger.info("Retrieved %d fired alert(s).", len(rows))

    entities = [_to_entity(row) for row in rows]
    table_storage.upsert_entities(TABLE_NAME, entities)
    logger.info("collect_monitor_alerts completed successfully.")
