import hashlib
import logging

import azure.functions as func

from shared import config, resource_graph, table_storage

logger = logging.getLogger(__name__)

bp = func.Blueprint()

TABLE_NAME = "DefenderAssessments"

# Query all unhealthy Defender for Cloud assessments across the management group.
_QUERY = """
securityresources
| where type =~ "microsoft.security/assessments"
| where properties.status.code =~ "Unhealthy"
| project id, name, subscriptionId, resourceGroup,
          displayName = tostring(properties.displayName),
          severity    = tostring(properties.metadata.severity),
          status      = tostring(properties.status.code),
          category    = tostring(properties.metadata.categories[0]),
          description = tostring(properties.metadata.description),
          remediation = tostring(properties.metadata.remediationDescription),
          resourceId  = tostring(properties.resourceDetails.Id)
""".strip()


def _row_key(row: dict) -> str:
    """Build a stable, compact RowKey from assessment name and resource ID."""
    raw = "|".join(
        [
            str(row.get("name", "")),
            str(row.get("resourceId", row.get("id", ""))),
        ]
    )
    return hashlib.md5(raw.encode()).hexdigest()


def _to_entity(row: dict) -> dict:
    sub_id = str(row.get("subscriptionId", "unknown"))
    return {
        "PartitionKey": table_storage.sanitize_key(sub_id),
        "RowKey": _row_key(row),
        "AssessmentId": str(row.get("id", "")),
        "AssessmentName": str(row.get("name", "")),
        "DisplayName": str(row.get("displayName", "")),
        "Severity": str(row.get("severity", "")),
        "Status": str(row.get("status", "")),
        "Category": str(row.get("category", "")),
        "Description": str(row.get("description", "")),
        "Remediation": str(row.get("remediation", "")),
        "ResourceId": str(row.get("resourceId", "")),
        "ResourceGroup": str(row.get("resourceGroup", "")),
        "SubscriptionId": sub_id,
    }


@bp.timer_trigger(
    schedule="%DEFENDER_ASSESSMENTS_SCHEDULE%",
    arg_name="mytimer",
    run_on_startup=False,
)
def collect_defender_assessments(mytimer: func.TimerRequest) -> None:
    if mytimer.past_due:
        logger.warning("collect_defender_assessments timer is past due.")

    management_group_id = config.get_management_group_id()
    logger.info(
        "Collecting Defender for Cloud assessments for management group '%s'.",
        management_group_id,
    )

    rows = resource_graph.query_resource_graph(_QUERY, management_group_id)
    logger.info("Retrieved %d unhealthy assessment(s).", len(rows))

    entities = [_to_entity(row) for row in rows]
    table_storage.upsert_entities(TABLE_NAME, entities)
    logger.info("collect_defender_assessments completed successfully.")
