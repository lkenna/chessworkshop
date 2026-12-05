from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from delivery.package import ROOT, allowed, inspect, manifest, write_zip
from chessworkshop.game import Game
from chessworkshop.session import Seat, create_seat
from tests.test_rules import play, position


class SeatTests(unittest.TestCase):
    def test_no_computer_in_two_player_mode(self):
        self.assertIsNone(create_seat(None, "white"))

    def test_white_human_plays_first(self):
        g = Game()
        seat = Seat(True, "material")
        self.assertFalse(seat.computer_turn(g))
        self.assertIsNone(seat.reply(g, Random(1)))
        self.assertFalse(g.history)

    def test_black_human_sees_opening_reply(self):
        g = Game()
        seat = Seat(False, "active")
        self.assertTrue(seat.computer_turn(g))
        reply = seat.reply(g, Random(2))
        self.assertIn("Computer played", reply)
        self.assertFalse(g.board.white)
        self.assertFalse(seat.computer_turn(g))

    def test_two_halfmoves_taken_back_for_white(self):
        g = Game()
        seat = Seat(True, "material")
        first = g.board
        play(g, "e4")
        seat.reply(g, Random(3))
        seat.take_back(g)
        self.assertEqual(g.board, first)
        self.assertFalse(g.history)

    def test_black_cannot_undo_first_computer_move(self):
        g = Game()
        seat = Seat(False, "random")
        seat.reply(g, Random(4))
        with self.assertRaisesRegex(ValueError, "not made"):
            seat.take_back(g)
        self.assertEqual(len(g.history), 1)

    def test_take_back_after_checkmating_last_move(self):
        g = play(Game(), "f3", "e5", "g4", "Qh4")
        seat = Seat(False, "random")
        seat.take_back(g)
        self.assertEqual(len(g.history), 3)
        self.assertFalse(g.board.white)
        self.assertIsNone(g.result())

    def test_claim_instead_of_move(self):
        g = position("7k/8/8/8/8/8/R7/K7 b - - 100 66")
        message = Seat(True, "active").reply(g, Random(6))
        self.assertIn("claims", message)
        self.assertEqual(g.result().score, "1/2-1/2")
        self.assertEqual(len(g.history), 0)

    def test_invalid_seat_configuration(self):
        with self.assertRaises(ValueError):
            create_seat("unknown", "white")
        with self.assertRaises(ValueError):
            create_seat("random", "blue")


class ArchiveTests(unittest.TestCase):
    def test_only_delivery_files_in_upload(self):
        files = manifest(ROOT)
        self.assertIn(".gitignore", files)
        self.assertIn("chessworkshop/__main__.py", files)
        self.assertIn("chessworkshop/web/board.js", files)
        self.assertIn("tests/test_rules.py", files)
        self.assertFalse(any(".git" in Path(name).parts for name in files))

    def test_local_state_and_build_outputs_excluded(self):
        for name in (
            ".git/HEAD",
            ".chessworkshop/game.json",
            "node_modules/chess.js",
            "chessworkshop/.env",
            "chessworkshop/__pycache__/board.pyc",
            "coverage/index.html",
            "tests/output.db",
            "delivery/private.txt",
        ):
            with self.subTest(name=name):
                self.assertFalse(allowed(name))

    def test_absolute_and_parent_paths_rejected(self):
        for name in ("/chessworkshop/game.py", "tests/../game.py", "tests\\game.py"):
            self.assertFalse(allowed(name))

    def test_reproducible_archive_bytes(self):
        files = manifest(ROOT)
        with TemporaryDirectory() as temp:
            one = Path(temp) / "one.zip"
            two = Path(temp) / "two.zip"
            write_zip(one, files)
            write_zip(two, dict(reversed(list(files.items()))))
            self.assertEqual(one.read_bytes(), two.read_bytes())
            with ZipFile(one) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(len(z.namelist()), len(files))

    def test_source_count_matches_manifest(self):
        files = manifest(ROOT)
        expected = sum(
            len(data.decode().splitlines())
            for name, data in files.items()
            if name.endswith(".py")
        )
        with TemporaryDirectory() as temp:
            archive = Path(temp) / "code.zip"
            write_zip(archive, files)
            size = inspect(archive)
            self.assertEqual(size.python, expected)
            self.assertGreater(size.javascript, 0)
            self.assertGreater(size.interface, 0)

    def test_reject_git_directory_in_zip(self):
        with TemporaryDirectory() as temp:
            archive = Path(temp) / "git.zip"
            with ZipFile(archive, "w") as z:
                z.writestr("chessworkshop/.git/config", "[core]")
            with self.assertRaisesRegex(ValueError, "Unexpected member"):
                inspect(archive)

    def test_reject_wrong_archive_root(self):
        with TemporaryDirectory() as temp:
            archive = Path(temp) / "root.zip"
            with ZipFile(archive, "w") as z:
                z.writestr("tests/test_rules.py", "")
            with self.assertRaisesRegex(ValueError, "Unexpected member"):
                inspect(archive)
