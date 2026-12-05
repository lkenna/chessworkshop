import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chessworkshop.board import Board, START
from chessworkshop.cli import load, save
from chessworkshop.desk import Desk, StalePosition
from chessworkshop.game import Game
from chessworkshop.library import Library, signature
from chessworkshop.notation import NotationError, Record, read, write
from tests.test_rules import play, position


class NotationTests(unittest.TestCase):
    def test_pawn_and_piece_input_roundtrip(self):
        g = play(Game(), "e2e4", "e5", "Nf3", "Nc6", "Bb5", "a6")
        text = write(g)
        self.assertIn("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 *", text)
        self.assertEqual(read(text).game.history, g.history)

    def test_import_black_to_move_at_later_number(self):
        fen = "7k/8/8/8/8/8/R7/K7 b - - 10 31"
        game = position(fen)
        play(game, "Kg7")
        exported = write(game)
        self.assertIn("31... Kg7", exported)
        record = read(exported)
        self.assertEqual(record.tags["FEN"], fen)
        self.assertEqual(record.game.board, game.board)

    def test_starting_board_does_not_export_stale_setup(self):
        text = write(Game(), {"FEN": "old", "SetUp": "1"})
        self.assertNotIn("[FEN", text)
        self.assertNotIn("[SetUp", text)

    def test_scholars_mate_result(self):
        record = read("1.e4 e5 2.Bc4 Nc6 3.Qh5 Nf6 4.Qxf7# 1-0")
        self.assertEqual(record.score, "1-0")
        self.assertEqual(record.game.result().reason, "checkmate")

    def test_branched_comments_are_ignored_in_mainline(self):
        record = read("1.e4 (1.d4 d5 (1...Nf6)) e5 { text ( not moves ) } 2.Nf3 *")
        self.assertEqual([name for _, name in record.game.history], ["e4", "e5", "Nf3"])

    def test_comments_can_touch_moves(self):
        a = read("e4{White starts}e5;inline comment\nNf3 *")
        self.assertEqual(len(a.game.history), 3)

    def test_numeric_and_symbolic_annotations(self):
        g = read("1. e4!? e5$1 2. Nf3 $2 Nc6?! *").game
        self.assertEqual([n for _, n in g.history], ["e4", "e5", "Nf3", "Nc6"])

    def test_header_escapes(self):
        tags = {"Event": 'Office "B" \\ final'}
        text = write(Game(), tags)
        record = read(text)
        self.assertEqual(record.tags["Event"], tags["Event"])

    def test_utf8_bom_and_whitespace(self):
        record = read('\ufeff[White "Ada"]\n\n  1.e4   e5\n*')
        self.assertEqual(record.tags["White"], "Ada")
        self.assertEqual(len(record.game.history), 2)

    def test_coordinate_import(self):
        record = read("e2e4 e7e5 g1f3 *")
        self.assertEqual(record.game.history[-1][1], "Nf3")

    def test_castling_zeros(self):
        g = position("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1")
        self.assertEqual(str(g.parse("0-0")), "e1g1")
        self.assertEqual(str(g.parse("0-0-0")), "e1c1")

    def test_file_disambiguation(self):
        g = position("7k/8/8/8/8/8/8/KN3N2 w - - 0 1")
        self.assertEqual(str(g.parse("Nbd2")), "b1d2")
        self.assertEqual(str(g.parse("Nfd2")), "f1d2")
        with self.assertRaises(ValueError):
            g.parse("Nd2")

    def test_rank_disambiguation(self):
        g = position("7k/8/8/8/R7/8/R7/1K6 w - - 0 1")
        self.assertEqual(str(g.parse("R2a3")), "a2a3")
        self.assertEqual(str(g.parse("R4a3")), "a4a3")

    def test_reject_invalid_continuation(self):
        with self.assertRaisesRegex(NotationError, "move 2"):
            read("e4 e5 Qxe8 *")

    def test_invalid_result_text(self):
        with self.assertRaises(NotationError):
            read('[Result "2-1"]\n\ne4')

    def test_mismatched_header_and_score(self):
        with self.assertRaisesRegex(NotationError, "disagree"):
            read('[Result "1-0"]\n\ne4 0-1')

    def test_score_must_fit_finished_board(self):
        with self.assertRaisesRegex(NotationError, "contradicts"):
            read("f3 e5 g4 Qh4# 1-0")

    def test_unclosed_comments_and_variations(self):
        for text in ("e4 {comment", "e4 (d4", "e4 )", "e4 }"):
            with self.subTest(text=text), self.assertRaises(NotationError):
                read(text)

    def test_unknown_header_format(self):
        for text in ("[White Ada]\ne4", '[Event "x"]\n[Event "y"]\ne4'):
            with self.assertRaises(NotationError):
                read(text)

    def test_newline_not_allowed_in_metadata(self):
        with self.assertRaises(NotationError):
            write(Game(), {"Event": "a\nb"})

    def test_single_game_reader_rejects_extra_game(self):
        with self.assertRaisesRegex(NotationError, "after result"):
            read("e4 1-0 d4 0-1")


class DrawClaimTests(unittest.TestCase):
    def test_intended_move_for_repetition(self):
        g = play(Game(), "Nf3", "Nf6", "Ng1", "Ng8", "Nf3", "Nf6", "Ng1")
        self.assertEqual(g.claims(), [])
        intended = g.parse("Ng8")
        self.assertIn("threefold repetition", g.prospective_claims(intended))
        initial = g.board
        g.claim(intended)
        self.assertEqual(g.board, initial)
        self.assertEqual(g.result().reason, "threefold repetition")

    def test_intended_pawn_resets_fifty_move_count(self):
        g = position("7k/8/8/8/8/8/P7/K7 w - - 99 60")
        self.assertEqual(g.prospective_claims(g.parse("a3")), [])
        self.assertIn("fifty-move rule", g.prospective_claims(g.parse("Kb1")))

    def test_fork_does_not_share_mutable_history(self):
        g = play(Game(), "e4", "e5")
        child = g.fork()
        play(child, "Nf3")
        self.assertEqual(len(g.history), 2)
        self.assertEqual(len(child.history), 3)
        self.assertNotEqual(g.keys, child.keys)
        self.assertNotEqual(g.counts, child.counts)

    def test_undo_drops_abandoned_position_key(self):
        g = Game()
        before = g.counts.copy()
        play(g, "e4")
        g.undo()
        self.assertEqual(dict(g.counts), dict(before))


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "nested" / "game.json"

    def test_save_roundtrip_initial_position(self):
        g = Game()
        save(g, self.path)
        restored = load(self.path)
        self.assertEqual(restored.board, g.board)
        self.assertEqual(restored.counts, g.counts)

    def test_save_roundtrip_custom_start_and_castle(self):
        g = position("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 7")
        play(g, "O-O", "O-O-O")
        save(g, self.path)
        restored = load(self.path)
        self.assertEqual(restored.history, g.history)
        self.assertEqual(restored.positions, g.positions)

    def test_claim_saved_before_intended_move(self):
        g = position("7k/8/8/8/8/8/R7/K7 w - - 99 60")
        g.claim(g.parse("Ra3"))
        save(g, self.path)
        restored = load(self.path)
        self.assertEqual(restored.result(), g.result())
        self.assertEqual(restored.intended, g.intended)

    def test_claimed_threefold_survives_restart(self):
        g = Game()
        for _ in range(2):
            play(g, "Nf3", "Nf6", "Ng1", "Ng8")
        g.claim()
        save(g, self.path)
        restored = load(self.path)
        self.assertEqual(restored.result(), g.result())

    def test_later_save_replaces_prior(self):
        g = play(Game(), "e4")
        save(g, self.path)
        play(g, "e5")
        save(g, self.path)
        self.assertEqual(load(self.path).board, g.board)

    def test_corrupt_move_rejected_on_read(self):
        save(Game(), self.path)
        value = json.loads(self.path.read_text())
        value["moves"] = ["e2e8"]
        self.path.write_text(json.dumps(value))
        with self.assertRaises(ValueError):
            load(self.path)

    def test_unknown_save_version(self):
        save(Game(), self.path)
        value = json.loads(self.path.read_text())
        value["version"] = 42
        self.path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "version"):
            load(self.path)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "games.db"
        self.db = Library(self.path)
        self.addCleanup(self.db.close)
        self.game = play(Game(), "e4", "c5", "Nf3")
        self.identifier = self.db.store_game("First game", self.game)

    def test_kept_game_reopens(self):
        with Library(self.path) as other:
            self.assertEqual(
                other.load(self.identifier).game.history, self.game.history
            )

    def test_metadata_search(self):
        record = Record({"White": "June", "Black": "Max"}, Game(), "1/2-1/2")
        self.db.keep("Final", record)
        self.assertEqual(len(self.db.games("june")), 1)
        self.assertEqual(len(self.db.games(score="1/2-1/2")), 1)
        self.assertEqual(len(self.db.games("first", score="0-1")), 0)

    def test_intermediate_position_lookup(self):
        matches = self.db.lookup(self.game.positions[1])
        self.assertEqual(matches, [(self.identifier, 1)])

    def test_continuation_counts_by_score(self):
        g = play(Game(), "e4", "e5")
        self.db.keep("Resigned game", Record({}, g, "0-1"))
        rows = self.db.continuations(Board.read())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].occurrences, 2)
        self.assertEqual(rows[0].black_wins, 1)
        self.assertEqual(rows[0].unfinished, 1)

    def test_notes_attach_to_a_specific_ply(self):
        self.db.note(self.identifier, 1, "Before c5")
        self.db.note(self.identifier, 1, "Updated")
        self.db.note(self.identifier, 3, "Final position")
        self.assertEqual(
            self.db.notes(self.identifier), {1: "Updated", 3: "Final position"}
        )

    def test_out_of_range_note_rejected(self):
        for ply in (-1, 4):
            with self.assertRaises(ValueError):
                self.db.note(self.identifier, ply, "out of bounds")

    def test_unknown_game_rejected(self):
        with self.assertRaises(ValueError):
            self.db.load(99999)

    def test_blank_title_rejected(self):
        with self.assertRaises(ValueError):
            self.db.store_game("  ", Game())
        self.assertEqual(len(self.db.games()), 1)

    def test_position_signature_ignores_uncapturable_target(self):
        g = play(Game(), "e4")
        other = Board.read(g.board.fen().replace(" e3 ", " - "))
        self.assertEqual(signature(g.board), signature(other))

    def test_signature_retains_castling_rights(self):
        b = Board.read()
        other = Board.read(b.fen().replace(" KQkq ", " - "))
        self.assertNotEqual(signature(b), signature(other))

    def test_literal_search_text(self):
        self.assertEqual(self.db.games("%"), [])
        self.assertEqual(self.db.games("'"), [])


class DeskTests(unittest.TestCase):
    def setUp(self):
        self.desk = Desk(seed=10)

    def order(self, kind, **arguments):
        return self.desk.instruction(
            dict(action=kind, revision=self.desk.revision, **arguments)
        )

    def test_snapshot_contains_ordinary_opening(self):
        state = self.desk.snapshot()
        self.assertEqual(state["fen"], START)
        self.assertEqual(len(state["moves"]), 20)
        self.assertEqual(state["total"], 0)

    def test_play_and_refresh(self):
        result = self.order("play", move="e2e4")
        self.assertEqual(result, self.desk.snapshot())
        self.assertFalse(result["white"])
        self.assertEqual(result["history"], [{"code": "e2e4", "san": "e4"}])

    def test_repeated_click_cannot_spend_second_turn(self):
        request = dict(action="play", revision=0, move="e2e4")
        self.desk.instruction(request)
        with self.assertRaises(StalePosition):
            self.desk.instruction(request)
        self.assertEqual(len(self.desk.game.history), 1)

    def test_illegal_move_keeps_revision(self):
        with self.assertRaises(ValueError):
            self.order("play", move="e2e8")
        self.assertEqual(self.desk.revision, 0)

    def test_historical_view_is_read_only(self):
        self.order("play", move="e4")
        initial = self.desk.snapshot(0)
        self.assertEqual(initial["fen"], START)
        self.assertEqual(initial["moves"], [])
        self.assertEqual(self.desk.snapshot()["cursor"], 1)

    def test_invalid_cursor(self):
        for index in (-1, 2, False):
            with self.assertRaises(ValueError):
                self.desk.snapshot(index)

    def test_undo_keeps_revision_monotonic(self):
        self.order("play", move="Nf3")
        current = self.order("undo")
        self.assertEqual(current["fen"], START)
        self.assertEqual(current["revision"], 2)

    def test_bot_uses_legal_move(self):
        previous = self.desk.snapshot()
        result = self.order("bot", style="random")
        code = result["history"][0]["code"]
        self.assertIn(code, [m["code"] for m in previous["moves"]])

    def test_new_promotion_position_offers_four_choices(self):
        result = self.order("new", fen="7k/P7/8/8/8/8/8/K7 w - - 0 1")
        options = [m["promotion"] for m in result["moves"] if m["start"] == "a7"]
        self.assertEqual(set(options), set("qrbn"))

    def test_import_export(self):
        self.order("import", pgn="e4 e5 Nf3 *")
        self.assertEqual(read(self.desk.export()).game.board, self.desk.game.board)

    def test_invalid_import_preserves_live_game(self):
        self.order("play", move="e4")
        original = self.desk.snapshot()
        with self.assertRaises(ValueError):
            self.order("import", pgn="e2e8 *")
        self.assertEqual(self.desk.snapshot(), original)

    def test_checkmate_blocks_bot(self):
        self.order("import", pgn="f3 e5 g4 Qh4# 0-1")
        with self.assertRaises(ValueError):
            self.order("bot")
        self.assertEqual(self.desk.snapshot()["result"]["score"], "0-1")

    def test_finished_game_export(self):
        self.order("import", pgn="f3 e5 g4 Qh4# 0-1")
        self.assertIn('[Result "0-1"]', self.desk.export())

    def test_square_report(self):
        self.assertIn("White knight", self.desk.describe("b1")[0])
