import unittest
from unittest.mock import MagicMock, patch

import azure.functions as func


def _make_timer(past_due: bool = False) -> func.TimerRequest:
    return MagicMock(spec=func.TimerRequest, past_due=past_due)


class TestRowKey(unittest.TestCase):
    """Verify the RowKey hashing logic for Defender assessment entities."""

    def test_same_input_produces_same_key(self):
        from blueprints.defender_assessments import _row_key

        row = {"name": "assess-001", "resourceId": "/sub/sub-1/vm/vm1"}
        self.assertEqual(_row_key(row), _row_key(row))

    def test_different_resource_produces_different_key(self):
        from blueprints.defender_assessments import _row_key

        row_a = {"name": "assess-001", "resourceId": "res-A"}
        row_b = {"name": "assess-001", "resourceId": "res-B"}
        self.assertNotEqual(_row_key(row_a), _row_key(row_b))

    def test_key_is_valid_md5_hex(self):
        from blueprints.defender_assessments import _row_key

        key = _row_key({"name": "n", "resourceId": "r"})
        self.assertEqual(len(key), 32)
        int(key, 16)  # Should not raise if valid hex


class TestToEntity(unittest.TestCase):
    """Unit tests for the _to_entity mapping helper."""

    def test_maps_all_projected_fields(self):
        from blueprints.defender_assessments import _to_entity

        row = {
            "id": "/subscriptions/sub-1/resourceGroups/rg1/providers/Microsoft.Compute/virtualMachines/vm1/providers/Microsoft.Security/assessments/assess-001",
            "name": "assess-001",
            "subscriptionId": "sub-1",
            "resourceGroup": "rg-1",
            "displayName": "Enable MFA for accounts with owner permissions",
            "severity": "High",
            "status": "Unhealthy",
            "category": "IdentityAndAccess",
            "description": "Multi-factor authentication should be enabled.",
            "remediation": "Enable MFA in Azure AD.",
            "resourceId": "/subscriptions/sub-1/resourceGroups/rg1/providers/Microsoft.Compute/virtualMachines/vm1",
        }
        entity = _to_entity(row)

        self.assertEqual(entity["PartitionKey"], "sub-1")
        self.assertEqual(entity["AssessmentName"], "assess-001")
        self.assertEqual(entity["DisplayName"],
                         "Enable MFA for accounts with owner permissions")
        self.assertEqual(entity["Severity"], "High")
        self.assertEqual(entity["Status"], "Unhealthy")
        self.assertEqual(entity["Category"], "IdentityAndAccess")
        self.assertEqual(entity["Remediation"], "Enable MFA in Azure AD.")
        self.assertEqual(entity["SubscriptionId"], "sub-1")
        self.assertEqual(entity["ResourceGroup"], "rg-1")

    def test_missing_optional_fields_default_to_empty_string(self):
        from blueprints.defender_assessments import _to_entity

        entity = _to_entity({"subscriptionId": "sub-1", "name": "n1"})
        self.assertEqual(entity["DisplayName"], "")
        self.assertEqual(entity["Severity"], "")
        self.assertEqual(entity["Remediation"], "")

    def test_missing_subscription_defaults_to_unknown(self):
        from blueprints.defender_assessments import _to_entity

        entity = _to_entity({"name": "n1"})
        self.assertEqual(entity["SubscriptionId"], "unknown")


class TestCollectDefenderAssessments(unittest.TestCase):
    """Integration-style unit tests for the timer function."""

    @patch("blueprints.defender_assessments.table_storage")
    @patch("blueprints.defender_assessments.resource_graph")
    @patch("blueprints.defender_assessments.config")
    def test_queries_arg_with_correct_management_group(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.defender_assessments import collect_defender_assessments

        mock_cfg.get_management_group_id.return_value = "mg-contoso"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_defender_assessments(_make_timer())

        mock_rg.query_resource_graph.assert_called_once()
        _, positional_args, _ = mock_rg.query_resource_graph.mock_calls[0]
        self.assertEqual(positional_args[1], "mg-contoso")

    @patch("blueprints.defender_assessments.table_storage")
    @patch("blueprints.defender_assessments.resource_graph")
    @patch("blueprints.defender_assessments.config")
    def test_upserts_to_defender_assessments_table(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.defender_assessments import collect_defender_assessments

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = [
            {
                "name": "assess-1",
                "subscriptionId": "sub-1",
                "resourceId": "rid-1",
                "displayName": "Test assessment",
                "severity": "High",
                "status": "Unhealthy",
            }
        ]
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_defender_assessments(_make_timer())

        table_name, entities = mock_ts.upsert_entities.call_args[0]
        self.assertEqual(table_name, "DefenderAssessments")
        self.assertEqual(len(entities), 1)
        self.assertEqual(entities[0]["Severity"], "High")

    @patch("blueprints.defender_assessments.table_storage")
    @patch("blueprints.defender_assessments.resource_graph")
    @patch("blueprints.defender_assessments.config")
    def test_past_due_logs_warning(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.defender_assessments import collect_defender_assessments

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        with self.assertLogs("blueprints.defender_assessments", level="WARNING") as log:
            collect_defender_assessments(_make_timer(past_due=True))

        self.assertTrue(any("past due" in line.lower() for line in log.output))

    @patch("blueprints.defender_assessments.table_storage")
    @patch("blueprints.defender_assessments.resource_graph")
    @patch("blueprints.defender_assessments.config")
    def test_empty_result_upserts_empty_list(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.defender_assessments import collect_defender_assessments

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_defender_assessments(_make_timer())

        mock_ts.upsert_entities.assert_called_once_with(
            "DefenderAssessments", [])


if __name__ == "__main__":
    unittest.main()
