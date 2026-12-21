import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nyx"))
import game_logic as logic
from game_knowledge import RULES, agent_guide


class GameKnowledgeTests(unittest.TestCase):
    def test_rules_are_available_to_agent(self):
        self.assertEqual(len(RULES), 12)
        self.assertIn("eight neighboring", RULES["mines"])
        for game, rule in RULES.items():
            self.assertIn(rule, agent_guide())
            self.assertGreater(len(rule), 100)

    def test_subset_proves_safe_without_enumeration(self):
        self.assertEqual(logic.mines(["11?", "???"], limit=0),
                         ("click", (0, 2), 0.0))

    def test_subset_proves_mine_without_enumeration(self):
        self.assertEqual(logic.mines(["13?", "???"], limit=0),
                         ("flag", (0, 2), 1.0))

    def test_invalid_subset(self):
        with self.assertRaises(ValueError):
            logic.mines(["21?", "???"])

    def test_hidden_board_has_no_proof(self):
        self.assertIsNone(logic.mines(["??", "??"]))

    def test_mines_transition(self):
        before = ["1?", "??"]
        self.assertTrue(logic.verify_mines_transition(before, ["1F", "??"], ("flag", (0, 1))))
        self.assertTrue(logic.verify_mines_transition(before, ["10", "00"], ("click", (0, 1))))
        self.assertFalse(logic.verify_mines_transition(before, ["1?", "F?"], ("flag", (0, 1))))
        self.assertFalse(logic.verify_mines_transition(before, ["20", "??"], ("click", (0, 1))))
