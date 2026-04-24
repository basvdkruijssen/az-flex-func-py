import unittest
from unittest.mock import MagicMock, patch

import azure.functions as func


def _make_timer(past_due: bool = False) -> func.TimerRequest:
    return MagicMock(spec=func.TimerRequest, past_due=past_due)


class TestToEntity(unittest.TestCase):
    """Unit tests for the _to_entity mapping helper."""

    def test_maps_all_projected_fields(self):
        from blueprints.monitor_alerts import _to_entity

        row = {
            "id": "/subscriptions/sub-123/providers/Microsoft.AlertsManagement/alerts/alert-abc",
            "name": "alert-abc",
            "subscriptionId": "sub-123",
            "resourceGroup": "rg-prod",
            "alertRule": "High CPU",
            "severity": "Sev1",
            "status": "New",
            "description": "CPU threshold exceeded",
            "firedTime": "2026-04-18T10:00:00Z",
            "targetResource": "/subscriptions/sub-123/resourceGroups/rg-prod/providers/Microsoft.Compute/virtualMachines/vm1",
        }
        entity = _to_entity(row)

        self.assertEqual(entity["PartitionKey"], "sub-123")
        self.assertEqual(entity["RowKey"], "alert-abc")
        self.assertEqual(entity["AlertId"], row["id"])
        self.assertEqual(entity["AlertRule"], "High CPU")
        self.assertEqual(entity["Severity"], "Sev1")
        self.assertEqual(entity["Status"], "New")
        self.assertEqual(entity["Description"], "CPU threshold exceeded")
        self.assertEqual(entity["FiredTime"], "2026-04-18T10:00:00Z")
        self.assertEqual(entity["SubscriptionId"], "sub-123")
        self.assertEqual(entity["ResourceGroup"], "rg-prod")

    def test_missing_optional_fields_default_to_empty_string(self):
        from blueprints.monitor_alerts import _to_entity

        entity = _to_entity({"subscriptionId": "sub-1", "name": "a1"})
        self.assertEqual(entity["AlertRule"], "")
        self.assertEqual(entity["Severity"], "")
        self.assertEqual(entity["Description"], "")
        self.assertEqual(entity["FiredTime"], "")

    def test_missing_subscription_defaults_to_unknown(self):
        from blueprints.monitor_alerts import _to_entity

        entity = _to_entity({"name": "a1"})
        self.assertEqual(entity["PartitionKey"], "unknown")
        self.assertEqual(entity["SubscriptionId"], "unknown")

    def test_key_sanitisation_applied(self):
        from blueprints.monitor_alerts import _to_entity

        # Slashes in subscription IDs (unusual but defensive test)
        entity = _to_entity({"subscriptionId": "sub/123", "name": "alert#1"})
        self.assertNotIn("/", entity["PartitionKey"])
        self.assertNotIn("#", entity["RowKey"])


class TestCollectMonitorAlerts(unittest.TestCase):
    """Integration-style unit tests for the timer function."""

    @patch("blueprints.monitor_alerts.table_storage")
    @patch("blueprints.monitor_alerts.resource_graph")
    @patch("blueprints.monitor_alerts.config")
    def test_queries_arg_with_correct_management_group(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.monitor_alerts import collect_monitor_alerts

        mock_cfg.get_management_group_id.return_value = "mg-contoso"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_monitor_alerts(_make_timer())

        mock_rg.query_resource_graph.assert_called_once()
        _, positional_args, _ = mock_rg.query_resource_graph.mock_calls[0]
        self.assertEqual(positional_args[1], "mg-contoso")

    @patch("blueprints.monitor_alerts.table_storage")
    @patch("blueprints.monitor_alerts.resource_graph")
    @patch("blueprints.monitor_alerts.config")
    def test_upserts_to_correct_table(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.monitor_alerts import collect_monitor_alerts

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = [
            {"id": "/sub/sub-1/alert/a", "name": "a", "subscriptionId": "sub-1"}
        ]
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_monitor_alerts(_make_timer())

        mock_ts.upsert_entities.assert_called_once()
        table_name, entities = mock_ts.upsert_entities.call_args[0]
        self.assertEqual(table_name, "MonitorAlerts")
        self.assertEqual(len(entities), 1)

    @patch("blueprints.monitor_alerts.table_storage")
    @patch("blueprints.monitor_alerts.resource_graph")
    @patch("blueprints.monitor_alerts.config")
    def test_empty_result_set_upserts_empty_list(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.monitor_alerts import collect_monitor_alerts

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_monitor_alerts(_make_timer())

        mock_ts.upsert_entities.assert_called_once_with("MonitorAlerts", [])

    @patch("blueprints.monitor_alerts.table_storage")
    @patch("blueprints.monitor_alerts.resource_graph")
    @patch("blueprints.monitor_alerts.config")
    def test_past_due_logs_warning(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.monitor_alerts import collect_monitor_alerts

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        with self.assertLogs("blueprints.monitor_alerts", level="WARNING") as log:
            collect_monitor_alerts(_make_timer(past_due=True))

        self.assertTrue(any("past due" in line.lower() for line in log.output))

    @patch("blueprints.monitor_alerts.table_storage")
    @patch("blueprints.monitor_alerts.resource_graph")
    @patch("blueprints.monitor_alerts.config")
    def test_multiple_rows_produce_multiple_entities(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.monitor_alerts import collect_monitor_alerts

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = [
            {"name": f"alert-{i}", "subscriptionId": "sub-1"} for i in range(5)
        ]
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_monitor_alerts(_make_timer())

        _, entities = mock_ts.upsert_entities.call_args[0]
        self.assertEqual(len(entities), 5)


if __name__ == "__main__":
    unittest.main()
