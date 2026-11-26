import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "studio"))
import flowplan_store


class FlowPlanStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        os.environ["FLOWPLAN_STATE_PATH"] = str(Path(self.temp.name) / "flowplan.json")
        self.store = importlib.reload(flowplan_store)

    def tearDown(self):
        self.temp.cleanup()
        os.environ.pop("FLOWPLAN_STATE_PATH", None)
        importlib.reload(flowplan_store)

    def test_seed_map_has_real_components_and_dependency_edges(self):
        status, state = self.store.handle("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(len(state["plans"]), 1)
        plan = state["plans"][0]
        cards = {card["id"]: card for card in plan["steps"]}
        self.assertIn("workbook", cards)
        self.assertIn("http", cards["browser"]["dependencies"])
        self.assertIn("storage", cards["drive"]["dependencies"])
        self.assertIn("accounting", cards["agent"]["dependencies"])

    def test_card_positions_and_feedback_persist(self):
        plan = self.store.handle("GET", "/api/state")[1]["plans"][0]
        plan_id = plan["id"]
        positions = {"browser": {"x": 27, "y": 41}}
        self.assertEqual(self.store.handle("POST", f"/api/plans/{plan_id}/positions", positions)[0], 200)
        added = self.store.handle("POST", f"/api/plans/{plan_id}/cards", {
            "title": "Deployment check", "description": "Validates the service", "type": "test",
        })
        self.assertEqual(added[0], 200)
        feedback = self.store.handle("POST", "/api/feedback", {
            "cardId": "deployment", "type": "question", "text": "Which port is private?",
        })[1]["id"]
        self.assertEqual(self.store.handle("POST", f"/api/feedback/{feedback}/answer", {"answer": "8443"})[0], 200)

        restored = importlib.reload(self.store)
        state = restored.handle("GET", "/api/state")[1]
        self.assertEqual(state["positions"][plan_id]["browser"], positions["browser"])
        self.assertTrue(any(card["title"] == "Deployment check" for card in state["plans"][0]["steps"]))
        self.assertEqual(state["feedbacks"][0]["answer"], "8443")


if __name__ == "__main__":
    unittest.main()
