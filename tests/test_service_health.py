import unittest
from unittest.mock import MagicMock, patch

import azure.functions as func


def _make_timer(past_due: bool = False) -> func.TimerRequest:
    return MagicMock(spec=func.TimerRequest, past_due=past_due)


class TestToEntity(unittest.TestCase):
    """Unit tests for the _to_entity mapping helper."""

    def test_maps_all_projected_fields(self):
        from blueprints.service_health import _to_entity

        row = {
            "id": "/subscriptions/sub-1/providers/Microsoft.ResourceHealth/events/evt-001",
            "name": "evt-001",
            "subscriptionId": "sub-1",
            "eventType": "ServiceIssue",
            "status": "Active",
            "title": "Storage outage in West Europe",
            "summary": "Customers may experience issues.",
            "impactStartTime": "2026-04-18T08:00:00Z",
            "impactedServices": '[{"ImpactedRegions":[],"ServiceName":"Storage"}]',
        }
        entity = _to_entity(row)

        self.assertEqual(entity["PartitionKey"], "sub-1")
        self.assertEqual(entity["RowKey"], "evt-001")
        self.assertEqual(entity["EventId"], row["id"])
        self.assertEqual(entity["EventType"], "ServiceIssue")
        self.assertEqual(entity["Status"], "Active")
        self.assertEqual(entity["Title"], "Storage outage in West Europe")
        self.assertEqual(entity["ImpactStartTime"], "2026-04-18T08:00:00Z")
        self.assertEqual(entity["SubscriptionId"], "sub-1")

    def test_missing_subscription_defaults_to_global(self):
        from blueprints.service_health import _to_entity

        entity = _to_entity({"name": "evt-x"})
        self.assertEqual(entity["PartitionKey"], "global")
        self.assertEqual(entity["SubscriptionId"], "global")

    def test_missing_optional_fields_default_to_empty_string(self):
        from blueprints.service_health import _to_entity

        entity = _to_entity({"subscriptionId": "sub-1", "name": "e1"})
        self.assertEqual(entity["EventType"], "")
        self.assertEqual(entity["Status"], "")
        self.assertEqual(entity["Summary"], "")


class TestCollectServiceHealth(unittest.TestCase):
    """Integration-style unit tests for the timer function."""

    @patch("blueprints.service_health.table_storage")
    @patch("blueprints.service_health.resource_graph")
    @patch("blueprints.service_health.config")
    def test_queries_arg_with_correct_management_group(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.service_health import collect_service_health

        mock_cfg.get_management_group_id.return_value = "mg-contoso"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_service_health(_make_timer())

        mock_rg.query_resource_graph.assert_called_once()
        _, positional_args, _ = mock_rg.query_resource_graph.mock_calls[0]
        self.assertEqual(positional_args[1], "mg-contoso")

    @patch("blueprints.service_health.table_storage")
    @patch("blueprints.service_health.resource_graph")
    @patch("blueprints.service_health.config")
    def test_upserts_to_service_health_events_table(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.service_health import collect_service_health

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = [
            {"name": "evt-1", "subscriptionId": "sub-1"}
        ]
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_service_health(_make_timer())

        table_name, _ = mock_ts.upsert_entities.call_args[0]
        self.assertEqual(table_name, "ServiceHealthEvents")

    @patch("blueprints.service_health.table_storage")
    @patch("blueprints.service_health.resource_graph")
    @patch("blueprints.service_health.config")
    def test_past_due_logs_warning(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.service_health import collect_service_health

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        with self.assertLogs("blueprints.service_health", level="WARNING") as log:
            collect_service_health(_make_timer(past_due=True))

        self.assertTrue(any("past due" in line.lower() for line in log.output))

    @patch("blueprints.service_health.table_storage")
    @patch("blueprints.service_health.resource_graph")
    @patch("blueprints.service_health.config")
    def test_empty_result_upserts_empty_list(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.service_health import collect_service_health

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_service_health(_make_timer())

        mock_ts.upsert_entities.assert_called_once_with(
            "ServiceHealthEvents", [])


if __name__ == "__main__":
    unittest.main()
