import hashlib
import unittest
from unittest.mock import MagicMock, patch

import azure.functions as func


def _make_timer(past_due: bool = False) -> func.TimerRequest:
    return MagicMock(spec=func.TimerRequest, past_due=past_due)


class TestRowKey(unittest.TestCase):
    """Verify the RowKey hashing logic for policy compliance entities."""

    def test_same_input_produces_same_key(self):
        from blueprints.policy_compliance import _row_key

        row = {
            "policyAssignmentName": "assign-tags",
            "policyDefinitionName": "require-tag",
            "resourceId": "/subscriptions/sub-1/resourceGroups/rg1/providers/Microsoft.Compute/virtualMachines/vm1",
        }
        self.assertEqual(_row_key(row), _row_key(row))

    def test_different_resource_produces_different_key(self):
        from blueprints.policy_compliance import _row_key

        row_a = {"policyAssignmentName": "a",
                 "policyDefinitionName": "d", "resourceId": "res-1"}
        row_b = {"policyAssignmentName": "a",
                 "policyDefinitionName": "d", "resourceId": "res-2"}
        self.assertNotEqual(_row_key(row_a), _row_key(row_b))

    def test_key_is_valid_md5_hex(self):
        from blueprints.policy_compliance import _row_key

        key = _row_key({"policyAssignmentName": "a", "resourceId": "r"})
        self.assertEqual(len(key), 32)
        int(key, 16)  # Should not raise if valid hex


class TestToEntity(unittest.TestCase):
    """Unit tests for the _to_entity mapping helper."""

    def test_maps_all_projected_fields(self):
        from blueprints.policy_compliance import _to_entity

        row = {
            "id": "/subscriptions/sub-1/providers/Microsoft.PolicyInsights/policyStates/latest",
            "subscriptionId": "sub-1",
            "resourceGroup": "rg-1",
            "resourceId": "/subscriptions/sub-1/resourceGroups/rg-1/providers/Microsoft.Compute/virtualMachines/vm1",
            "policyAssignmentName": "require-tags",
            "policyDefinitionName": "tag-policy",
            "complianceState": "NonCompliant",
            "policyTimestamp": "2026-04-18T00:00:00Z",
        }
        entity = _to_entity(row)

        self.assertEqual(entity["PartitionKey"], "sub-1")
        self.assertEqual(entity["PolicyAssignmentName"], "require-tags")
        self.assertEqual(entity["PolicyDefinitionName"], "tag-policy")
        self.assertEqual(entity["ComplianceState"], "NonCompliant")
        self.assertEqual(entity["PolicyTimestamp"], "2026-04-18T00:00:00Z")
        self.assertEqual(entity["SubscriptionId"], "sub-1")
        self.assertEqual(entity["ResourceGroup"], "rg-1")

    def test_missing_optional_fields_default_to_empty_string(self):
        from blueprints.policy_compliance import _to_entity

        entity = _to_entity({"subscriptionId": "sub-1"})
        self.assertEqual(entity["PolicyAssignmentName"], "")
        self.assertEqual(entity["ResourceId"], "")


class TestCollectPolicyCompliance(unittest.TestCase):
    """Integration-style unit tests for the timer function."""

    @patch("blueprints.policy_compliance.table_storage")
    @patch("blueprints.policy_compliance.resource_graph")
    @patch("blueprints.policy_compliance.config")
    def test_queries_arg_with_correct_management_group(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.policy_compliance import collect_policy_compliance

        mock_cfg.get_management_group_id.return_value = "mg-contoso"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_policy_compliance(_make_timer())

        mock_rg.query_resource_graph.assert_called_once()
        _, positional_args, _ = mock_rg.query_resource_graph.mock_calls[0]
        self.assertEqual(positional_args[1], "mg-contoso")

    @patch("blueprints.policy_compliance.table_storage")
    @patch("blueprints.policy_compliance.resource_graph")
    @patch("blueprints.policy_compliance.config")
    def test_upserts_to_policy_compliance_table(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.policy_compliance import collect_policy_compliance

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = [
            {
                "subscriptionId": "sub-1",
                "policyAssignmentName": "p1",
                "policyDefinitionName": "d1",
                "resourceId": "rid-1",
            }
        ]
        mock_ts.sanitize_key.side_effect = lambda v: v

        collect_policy_compliance(_make_timer())

        table_name, entities = mock_ts.upsert_entities.call_args[0]
        self.assertEqual(table_name, "PolicyCompliance")
        self.assertEqual(len(entities), 1)

    @patch("blueprints.policy_compliance.table_storage")
    @patch("blueprints.policy_compliance.resource_graph")
    @patch("blueprints.policy_compliance.config")
    def test_past_due_logs_warning(self, mock_cfg, mock_rg, mock_ts):
        from blueprints.policy_compliance import collect_policy_compliance

        mock_cfg.get_management_group_id.return_value = "mg-test"
        mock_rg.query_resource_graph.return_value = []
        mock_ts.sanitize_key.side_effect = lambda v: v

        with self.assertLogs("blueprints.policy_compliance", level="WARNING") as log:
            collect_policy_compliance(_make_timer(past_due=True))

        self.assertTrue(any("past due" in line.lower() for line in log.output))


if __name__ == "__main__":
    unittest.main()
