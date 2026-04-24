import hashlib
import logging

import azure.functions as func

from shared import config, resource_graph, table_storage

logger = logging.getLogger(__name__)

bp = func.Blueprint()

TABLE_NAME = "PolicyCompliance"

# Query all non-compliant policy states across the management group.
_QUERY = """
policyresources
| where type =~ "microsoft.policyinsights/policystates"
| where properties.complianceState =~ "NonCompliant"
| project id, subscriptionId, resourceGroup,
          resourceId           = tostring(properties.resourceId),
          policyAssignmentName = tostring(properties.policyAssignmentName),
          policyDefinitionName = tostring(properties.policyDefinitionName),
          complianceState      = tostring(properties.complianceState),
          policyTimestamp      = tostring(properties.timestamp)
""".strip()


def _row_key(row: dict) -> str:
    """Build a stable, compact RowKey by hashing the combination of assignment,
    definition, and resource ID — avoids invalid characters and length limits."""
    raw = "|".join(
        [
            str(row.get("policyAssignmentName", "")),
            str(row.get("policyDefinitionName", "")),
            str(row.get("resourceId", row.get("id", ""))),
        ]
    )
    return hashlib.md5(raw.encode()).hexdigest()


def _to_entity(row: dict) -> dict:
    sub_id = str(row.get("subscriptionId", "unknown"))
    return {
        "PartitionKey": table_storage.sanitize_key(sub_id),
        "RowKey": _row_key(row),
        "PolicyStateId": str(row.get("id", "")),
        "ResourceId": str(row.get("resourceId", "")),
        "ResourceGroup": str(row.get("resourceGroup", "")),
        "PolicyAssignmentName": str(row.get("policyAssignmentName", "")),
        "PolicyDefinitionName": str(row.get("policyDefinitionName", "")),
        "ComplianceState": str(row.get("complianceState", "")),
        "PolicyTimestamp": str(row.get("policyTimestamp", "")),
        "SubscriptionId": sub_id,
    }


@bp.timer_trigger(
    schedule="%POLICY_COMPLIANCE_SCHEDULE%",
    arg_name="mytimer",
    run_on_startup=False,
)
def collect_policy_compliance(mytimer: func.TimerRequest) -> None:
    if mytimer.past_due:
        logger.warning("collect_policy_compliance timer is past due.")

    management_group_id = config.get_management_group_id()
    logger.info(
        "Collecting Policy compliance data for management group '%s'.", management_group_id
    )

    rows = resource_graph.query_resource_graph(_QUERY, management_group_id)
    logger.info("Retrieved %d non-compliant policy state(s).", len(rows))

    entities = [_to_entity(row) for row in rows]
    table_storage.upsert_entities(TABLE_NAME, entities)
    logger.info("collect_policy_compliance completed successfully.")
