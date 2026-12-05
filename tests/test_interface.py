"""Drive the public terminal and loopback HTTP interfaces."""

import http.client
import json
from pathlib import Path
import subprocess
import sys
import unittest

from chessworkshop.board import START, square
from chessworkshop.compare import Comparison
from chessworkshop.game import Game
from chessworkshop.lessons import explain
from chessworkshop.series import Settings
from tests.test_rules import play, position

ROOT = Path(__file__).resolve().parents[1]


class ExplanationTests(unittest.TestCase):
    def test_opening_pawn_double(self):
        answer = explain(Game(), "e2", "e4")
        self.assertTrue(answer.allowed)
        self.assertIn("two clear", " ".join(answer.details))

    def test_blocked_bishop(self):
        answer = explain(Game(), "c1", "f4")
        self.assertFalse(answer.allowed)
        self.assertIn("blocked", answer.headline)
        self.assertIn("d2", " ".join(answer.details))

    def test_wrong_color(self):
        self.assertIn("turn", explain(Game(), "e7", "e5").headline)

    def test_friendly_target(self):
        self.assertIn("own piece", explain(Game(), "a1", "a2").headline)

    def test_pinned_piece_explanation(self):
        game = position("4r2k/8/8/8/8/8/4N3/4K3 w - - 0 1")
        self.assertIn("exposes", explain(game, "e2", "g3").headline)

    def test_check_evasion(self):
        game = position("4r2k/8/8/8/8/8/8/R3K3 w - - 0 1")
        self.assertIn("in check", explain(game, "a1", "a2").headline)

    def test_castling_rights(self):
        game = position("7k/8/8/8/8/8/8/4K2R w - - 0 1")
        self.assertIn("right", explain(game, "e1", "g1").headline)

    def test_en_passant_explanation(self):
        game = play(Game(), "e4", "a6", "e5", "d5")
        self.assertIn("En passant", " ".join(explain(game, "e5", "d6").details))

    def test_promotion_choices(self):
        g = position("7k/P7/8/8/8/8/8/K7 w - - 0 1")
        answer = explain(g, "a7", "a8")
        self.assertTrue(answer.allowed)
        self.assertIn("a8=N", answer.details[0])

    def test_knight_pattern(self):
        answer = explain(Game(), "b1", "b4")
        self.assertFalse(answer.allowed)
        self.assertIn("jump", " ".join(answer.details))

    def test_explanation_does_not_mutate(self):
        game = Game()
        explain(game, "e2", "e4")
        self.assertEqual(game.board.fen(), START)
        self.assertFalse(game.history)


class AlternativeMoveTests(unittest.TestCase):
    def setUp(self):
        self.game = play(Game(), "e4", "e5")
        self.settings = Settings("active", "random", 3)
        self.comparison = Comparison(self.game, "Nf3", "Bc4", self.settings)

    def test_same_move_rejected_even_with_two_spellings(self):
        with self.assertRaises(ValueError):
            Comparison(self.game, "Nf3", "g1f3", self.settings)

    def test_invalid_candidate_rejected(self):
        with self.assertRaises(ValueError):
            Comparison(self.game, "Nf3", "e1e8", self.settings)

    def test_branch_starts_with_selected_action(self):
        self.comparison.run(42, 1)
        left = self.comparison.revisit(0, False)
        right = self.comparison.revisit(0, True)
        self.assertEqual(left.history[2][1], "Nf3")
        self.assertEqual(right.history[2][1], "Bc4")
        self.assertEqual(self.game.history, left.history[:2])

    def test_seed_order_and_branch_length(self):
        study = self.comparison.run(41, 3)
        self.assertEqual([p.seed for p in study.results], [41, 42, 43])
        for pair in study.results:
            self.assertEqual(pair.left.plies, 4)
            self.assertEqual(pair.right.plies, 4)

    def test_original_board_stays_independent(self):
        original = self.game.board
        self.comparison.run(33, 4)
        self.assertIs(self.game.board, original)
        self.assertEqual(len(self.game.history), 2)

    def test_unfinished_pairs_excluded_from_score(self):
        self.comparison.run(33, 1)
        pair = self.comparison.results[0]
        self.assertIsNone(pair.difference(True))
        self.assertIn("0 completed", " ".join(self.comparison.report()))

    def test_game_over_rejected(self):
        g = play(Game(), "f3", "e5", "g4", "Qh4#")
        with self.assertRaises(ValueError):
            Comparison(g, "Nf3", "e4", self.settings)

    def test_forced_mate_branch_gets_points(self):
        g = position("7k/8/5KQ1/8/8/8/8/8 w - - 0 1")
        comp = Comparison(g, "Qg7", "Qe4", Settings("random", "random", 1)).run(3, 1)
        self.assertEqual(comp.results[0].left.points_for(True), 1)
        self.assertEqual(comp.results[0].left.reason, "checkmate")


class TerminalTests(unittest.TestCase):
    def invoke(self, args, stdin=""):
        return subprocess.run(
            [sys.executable, "-B", "-m", "chessworkshop", *args],
            input=stdin,
            text=True,
            capture_output=True,
            cwd=ROOT,
            timeout=30,
        )

    def test_one_command_starts_board(self):
        result = self.invoke([], "quit\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("White to move", result.stdout)
        self.assertIn("a b c d e f g h", result.stdout)

    def test_manual_game_through_mate(self):
        result = self.invoke([], "f3\ne5\ng4\nQh4\nhistory\nquit\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0-1 checkmate", result.stdout)
        self.assertIn("f3 e5 g4 Qh4#", result.stdout)

    def test_illegal_order_can_be_corrected(self):
        result = self.invoke([], "e2e5\ne4\nfen\nquit\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Illegal", result.stdout)
        self.assertIn(" b KQkq e3 0 1", result.stdout)

    def test_computer_one_turn(self):
        result = self.invoke(["--seed", "19"], "e4\nbot\nhistory\nquit\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertGreaterEqual(result.stdout.count("White to move"), 2)

    def test_quick_seeded_batch(self):
        args = ["--simulate", "3", "--seed", "32", "--limit", "5"]
        first = self.invoke(args)
        second = self.invoke(args)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertIn("simulation limit: 3", first.stdout)

    def test_paired_cli(self):
        result = self.invoke(["--paired", "2", "--seed", "4", "--limit", "2"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("4 games from seed 4", result.stdout)

    def test_whole_tree_command(self):
        result = self.invoke(["--perft", "2"])
        self.assertEqual(result.stdout.strip(), "400")

    def test_divide_command(self):
        result = self.invoke(["--divide", "1"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Total: 20 positions", result.stdout)

    def test_invalid_depth_rejected(self):
        result = self.invoke(["--perft", "-1"])
        self.assertNotEqual(result.returncode, 0)

    def test_invalid_position_error(self):
        result = self.invoke(["--fen", "invalid"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FEN", result.stderr)

    def test_edit_then_leave(self):
        result = self.invoke(
            [], "edit\nmove e2 e4\nturn black\ncheck\nplay\nfen\nquit\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Ready to play", result.stdout)
        self.assertIn(" b KQkq - 0 1", result.stdout)

    def test_fork_from_review(self):
        result = self.invoke([], "e4\ne5\nreview\nback\nfork\nc5\nhistory\nquit\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("e4 c5", result.stdout)

    def test_why_command(self):
        result = self.invoke([], "why e2 e4\nquit\n")
        self.assertIn("Legal move.", result.stdout)

    def test_terminal_eof(self):
        result = self.invoke([])
        self.assertEqual(result.returncode, 0, result.stderr)


class WebServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = subprocess.Popen(
            [sys.executable, "-B", "-m", "chessworkshop", "--board", "--port", "0"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            cwd=ROOT,
        )
        cls.addClassCleanup(cls.stop)
        line = cls.server.stdout.readline()
        if not line.startswith("Chess board:"):
            raise RuntimeError("Browser service did not start")
        cls.port = int(line.strip().rsplit(":", 1)[1])

    @classmethod
    def stop(cls):
        cls.server.terminate()
        cls.server.wait(timeout=5)
        cls.server.stdout.close()

    def request(self, method, path, body=None, kind="application/json"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers={"Content-Type": kind})
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def json(self, method, path, body=None):
        code, data = self.request(
            method, path, json.dumps(body) if body is not None else None
        )
        return code, json.loads(data)

    def setUp(self):
        _, position = self.json("GET", "/position")
        self.json("POST", "/order", dict(action="new", revision=position["revision"]))

    def test_static_app_assets(self):
        for path, token in (
            ("/", "Chess Workshop"),
            ("/board.js", "clickSquare"),
            ("/style.css", "#board"),
        ):
            with self.subTest(path=path):
                code, data = self.request("GET", path)
                self.assertEqual(code, 200)
                self.assertIn(token, data.decode())

    def test_http_order_observable_after_refresh(self):
        _, before = self.json("GET", "/position")
        code, after = self.json(
            "POST",
            "/order",
            dict(action="play", revision=before["revision"], move="d4"),
        )
        self.assertEqual(code, 200)
        self.assertEqual(after["board"][square("d4")], "P")
        self.assertEqual(self.json("GET", "/position")[1], after)

    def test_conflicting_revisions_return_conflict(self):
        code, response = self.json(
            "POST", "/order", dict(action="play", revision=-100, move="d4")
        )
        self.assertEqual(code, 409)
        self.assertIn("changed", response["error"])

    def test_wrong_media_type(self):
        code, _ = self.request("POST", "/order", "{}", "text/plain")
        self.assertEqual(code, 415)

    def test_invalid_json_fails_without_commit(self):
        _, initial = self.json("GET", "/position")
        code, _ = self.request("POST", "/order", "{")
        self.assertEqual(code, 400)
        self.assertEqual(initial, self.json("GET", "/position")[1])

    def test_unknown_route(self):
        code, _ = self.request("GET", "/missing")
        self.assertEqual(code, 404)

    def test_snapshot_out_of_range(self):
        code, out = self.json("GET", "/position?index=10000")
        self.assertEqual(code, 400)
        self.assertIn("move", out["error"])

    def test_inspect_square(self):
        code, out = self.json("GET", "/inspect?square=b1")
        self.assertEqual(code, 200)
        self.assertIn("White knight", out[0])

    def test_export_as_text(self):
        code, data = self.request("GET", "/notation")
        self.assertEqual(code, 200)
        self.assertIn(b'[Result "*"]', data)
