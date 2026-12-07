import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trail_devnet_runner import (
    balance_gini, collect_validator_gini, finalize_validator_gini, validator_gini_snapshot,
)


def validator(index, effective_balance, balance, status="active_ongoing"):
    return {
        "index": str(index),
        "status": status,
        "balance": str(balance),
        "validator": {"effective_balance": str(effective_balance)},
    }


class DevnetValidatorGiniTests(unittest.TestCase):
    def test_gini_of_equal_and_unequal_balances_is_scale_invariant(self):
        self.assertEqual(balance_gini([32, 32, 32]), 0)
        self.assertEqual(balance_gini([3, 1]), 0.25)
        self.assertEqual(balance_gini([3000, 1000]), 0.25)
        self.assertEqual(balance_gini([0, 0, 9]), 2 / 3)

    def test_invalid_population_is_not_reported_as_zero(self):
        for values in ([], [0, 0], [-1, 3]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                balance_gini(values)

    @patch("trail_devnet_runner.get_json")
    def test_snapshot_is_pinned_to_state_root_and_uses_active_validators(self, get_json):
        get_json.side_effect = [
            {"data": {"root": "0xabcd", "canonical": True, "header": {"message": {
                "slot": "15", "state_root": "0x1234",
            }}}},
            {
                "execution_optimistic": False,
                "finalized": True,
                "data": [
                    validator(2, 32, 40, "active_exiting"),
                    validator(0, 32, 24),
                    validator(1, 100, 100, "pending_queued"),
                ],
            },
        ]
        row = validator_gini_snapshot("http://cl", 15, 8)
        self.assertEqual([call.args[0] for call in get_json.call_args_list], [
            "http://cl/eth/v1/beacon/headers/15",
            "http://cl/eth/v1/beacon/states/0x1234/validators",
        ])
        self.assertEqual([v["validator_index"] for v in row["validators"]], [0, 2])
        self.assertEqual(row["validator_count"], 2)
        self.assertEqual(row["effective_stake_gini"], 0)
        self.assertEqual(row["beacon_balance_gini"], 0.125)
        self.assertEqual(row["epoch"], 1)
        self.assertTrue(row["finalized"])

    @patch("trail_devnet_runner.validator_gini_snapshot")
    def test_historical_window_samples_end_of_epoch_and_reports_missing_states(self, snapshot):
        def sample(_endpoint, slot, _slots_per_epoch):
            if slot == 39:
                raise ValueError("state unavailable")
            return {
                "slot": slot,
                "block_root": f"block_{slot}",
                "state_root": f"state_{slot}",
                "effective_stake_gini": 0.1,
                "beacon_balance_gini": slot / 100,
                "validators": [{"validator_index": 0}],
            }

        snapshot.side_effect = sample
        samples, errors = collect_validator_gini("http://cl", 35, 51, 8, 0, 3)
        self.assertEqual([call.args[1] for call in snapshot.call_args_list], [34, 39, 47, 50])
        with patch("trail_devnet_runner.canonical_validator_header", side_effect=self.header):
            result = finalize_validator_gini("http://cl", 35, 51, samples, errors)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["errors"][0]["slot"], 39)
        self.assertTrue(result["same_endpoint_cohort"])
        self.assertEqual(result["effective_stake_gini_delta"], 0)
        self.assertAlmostEqual(result["beacon_balance_gini_delta"], 0.16)

    @staticmethod
    def header(_endpoint, slot):
        return {"block_root": f"block_{slot}", "state_root": f"state_{slot}", "finalized": True}

    def test_delta_is_omitted_when_endpoint_cohort_changes(self):
        samples = [
            {"slot": slot, **self.header("http://cl", slot), "validators": [{"validator_index": slot}]}
            for slot in (0, 2)
        ]
        with patch("trail_devnet_runner.canonical_validator_header", side_effect=self.header):
            result = finalize_validator_gini("http://cl", 0, 3, samples, [])
        self.assertFalse(result["same_endpoint_cohort"])
        self.assertNotIn("effective_stake_gini_delta", result)

    def test_snapshot_replaced_by_a_reorg_is_excluded(self):
        snapshot = {"slot": 2, "block_root": "previous", "state_root": "previous"}
        with patch("trail_devnet_runner.canonical_validator_header", side_effect=self.header):
            result = finalize_validator_gini("http://cl", 0, 3, [snapshot], [])
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["snapshots"], [])
        self.assertIn("no longer canonical", result["errors"][0]["error"])


if __name__ == "__main__":
    unittest.main()
