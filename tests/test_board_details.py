import unittest

from chessworkshop.desk import Desk


class PositionPanelTests(unittest.TestCase):
    def setUp(self):
        self.desk = Desk(seed=8)

    def move(self, text, **options):
        return self.desk.instruction(
            dict(action="play", revision=self.desk.revision, move=text, **options)
        )

    def test_captures_and_material_follow_history_cursor(self):
        self.move("e4")
        self.move("d5")
        state = self.move("exd5")
        self.assertEqual(state["captured"], ["p"])
        self.assertEqual(state["material"], 100)
        self.assertEqual(state["last_move"], "exd5")
        self.assertEqual(self.desk.snapshot(2)["captured"], [])
        self.assertEqual(self.desk.snapshot(2)["material"], 0)

    def test_en_passant_capture_is_in_panel(self):
        for move in ("e4", "a6", "e5", "d5", "exd6"):
            state = self.move(move)
        self.assertEqual(state["captured"], ["p"])

    def test_reply_uses_same_revision_and_returns_control(self):
        state = self.move("e4", reply="active")
        self.assertTrue(state["white"])
        self.assertEqual(state["total"], 2)
        self.assertEqual(state["revision"], 1)

    def test_bad_reply_does_not_commit_human_move(self):
        with self.assertRaises(ValueError):
            self.move("e4", reply="unknown")
        self.assertEqual(self.desk.snapshot()["total"], 0)

    def test_computer_stops_at_mate(self):
        for move in ("f3", "e5", "g4"):
            self.move(move)
        state = self.move("Qh4", reply="material")
        self.assertEqual(state["total"], 4)
        self.assertEqual(state["result"]["reason"], "checkmate")
