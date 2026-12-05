from dataclasses import replace
from random import Random
import unittest

from chessworkshop.analysis import ScoreSheet, control_map
from chessworkshop.board import Board, START, square
from chessworkshop.counts import Leaves, compare_rules, divide, profile
from chessworkshop.game import Game, StandardRules
from chessworkshop.geometry import (
    between,
    controllers,
    covered,
    describe_square,
    pins,
)
from chessworkshop.position import Draft
from chessworkshop.review import Cursor
from chessworkshop.search import Explorer, assess, pawn_structure
from chessworkshop.series import Series, Settings, Ticket
from tests.test_rules import play, position


class GeometryTests(unittest.TestCase):
    def test_between_excludes_endpoints(self):
        self.assertEqual(
            between(square("a1"), square("a4")), (square("a2"), square("a3"))
        )

    def test_between_reverses(self):
        forward = between(square("a1"), square("h8"))
        backward = between(square("h8"), square("a1"))
        self.assertEqual(forward, tuple(reversed(backward)))

    def test_between_nonaligned_squares(self):
        self.assertEqual(between(square("a1"), square("b4")), ())
        self.assertEqual(between(0, 0), ())

    def test_pawn_covers_diagonals_even_without_targets(self):
        b = Board.read()
        self.assertEqual(covered(b, square("e2")), {square("d3"), square("f3")})
        self.assertEqual(covered(b, square("e7")), {square("d6"), square("f6")})

    def test_bishop_covers_own_blocker(self):
        b = Board.read()
        self.assertEqual(covered(b, square("c1")), {square("b2"), square("d2")})

    def test_empty_square_covers_nothing(self):
        self.assertEqual(covered(Board.read(), square("e4")), set())

    def test_overlay_matches_engine_attack_query(self):
        game = Game()
        rng = Random(3)
        for _ in range(12):
            table = controllers(game.board)
            for target in range(64):
                for white in (False, True):
                    actual = any(
                        game.board.cells[i].isupper() == white for i in table[target]
                    )
                    self.assertEqual(actual, game.board.attacked(target, white))
            game.play(rng.choice(game.moves))

    def test_absolute_pin_identifies_attacker(self):
        g = position("4r2k/8/8/8/8/8/4N3/4K3 w - - 0 1")
        self.assertEqual(pins(g.board, True), {square("e2"): square("e8")})
        self.assertEqual(pins(g.board, False), {})

    def test_two_blockers_remove_absolute_pin(self):
        g = position("4r2k/8/8/8/8/4P3/4N3/4K3 w - - 0 1")
        self.assertEqual(pins(g.board, True), {})

    def test_inspection_reports_actual_destinations(self):
        result = describe_square(Game(), square("g1"))
        self.assertIn("White knight", result[0])
        self.assertIn("Nf3", result[-1])
        self.assertIn("Nh3", result[-1])


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.game = play(Game(), "e4", "d5", "exd5", "Qxd5", "Nc3")

    def test_balanced_trade(self):
        sheet = ScoreSheet(self.game)
        self.assertEqual(sheet.white.captures["P"], 1)
        self.assertEqual(sheet.black.captures["P"], 1)
        self.assertEqual(sheet.opening.balance, sheet.closing.balance)

    def test_capture_tags(self):
        sheet = ScoreSheet(self.game)
        events = sheet.find(tag="capture")
        self.assertEqual([m.san for m in events], ["exd5", "Qxd5"])

    def test_filters_combine(self):
        sheet = ScoreSheet(self.game)
        events = sheet.find(tag="capture", piece="q", white=False, square=square("d5"))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].ply, 4)

    def test_statistics_use_played_halfmoves(self):
        sheet = ScoreSheet(self.game)
        self.assertEqual(sheet.white.turns, 3)
        self.assertEqual(sheet.black.turns, 2)
        self.assertEqual(sum(sheet.white.arrivals.values()), 3)
        self.assertEqual(sheet.black.taken_value, 100)

    def test_swings_are_signed_from_white(self):
        sheet = ScoreSheet(self.game)
        self.assertEqual([value for moment, value in sheet.swings()], [100, -100])

    def test_en_passant_count(self):
        g = play(Game(), "e4", "a6", "e5", "d5", "exd6")
        last = ScoreSheet(g).moments[-1]
        self.assertTrue(last.passing)
        self.assertEqual(last.captured, "p")

    def test_promotion_count(self):
        g = position("7k/P7/8/8/8/8/8/K7 w - - 0 1")
        play(g, "a8=R")
        sheet = ScoreSheet(g)
        self.assertEqual(sheet.white.promotions["R"], 1)
        self.assertEqual(sheet.closing.balance - sheet.opening.balance, 400)

    def test_control_map_dimensions(self):
        lines = control_map(self.game.board)
        self.assertEqual(len(lines), 10)
        for line in lines[1:9]:
            self.assertEqual(len(line.split()), 9)


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.draft = Draft(Board.read())

    def test_standard_position_validates(self):
        self.assertEqual(self.draft.problems(), [])
        self.assertEqual(self.draft.finish().fen(), START)

    def test_replacing_king_is_reported(self):
        self.draft.put("Q", "e1")
        self.assertTrue(any(p.field == "Kings" for p in self.draft.problems()))

    def test_edit_isolated_from_source(self):
        original = Board.read()
        draft = Draft(original)
        draft.move("e2", "e4")
        self.assertEqual(original.cells[square("e2")], "P")
        self.assertEqual(draft.cells[square("e4")], "P")

    def test_rights_depend_on_home_squares(self):
        self.draft.put(".", "h1")
        self.assertTrue(any(p.field == "Castling" for p in self.draft.problems()))
        self.draft.castling("Qkq")
        self.assertEqual(self.draft.problems(), [])

    def test_castling_input(self):
        with self.assertRaises(ValueError):
            self.draft.castling("x")
        self.draft.castling("-")
        self.assertEqual(self.draft.rights, "")

    def test_wrong_en_passant_rank(self):
        self.draft.passing("b3")
        self.assertTrue(any(p.field == "En passant" for p in self.draft.problems()))

    def test_en_passant_requires_previous_pawn_move(self):
        draft = Draft(play(Game(), "e4").board)
        self.assertEqual(draft.problems(), [])
        draft.quiet = 3
        self.assertTrue(any(p.field == "En passant" for p in draft.problems()))

    def test_nonmoving_side_cannot_be_in_check(self):
        g = position("4k3/8/8/8/4R3/8/8/K7 w - - 0 1")
        self.assertTrue(any(p.field == "Check" for p in Draft(g.board).problems()))

    def test_back_rank_pawn_rejected(self):
        self.draft.put("P", "a1")
        with self.assertRaises(ValueError):
            self.draft.finish()

    def test_empty_origin_rejected(self):
        with self.assertRaises(ValueError):
            self.draft.move("e4", "e5")

    def test_bad_piece_rejected(self):
        for piece in ("A", "king", "", "NN"):
            with self.assertRaises(ValueError):
                self.draft.put(piece, "e4")

    def test_invalid_counter_update_is_atomic(self):
        with self.assertRaises(ValueError):
            self.draft.counters(4, 0)
        self.assertEqual(self.draft.quiet, 0)
        self.assertEqual(self.draft.number, 1)


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.game = play(Game(), "e4", "d5", "exd5", "Qxd5", "Nc3")
        self.cursor = Cursor(self.game)

    def test_review_starts_at_current_position(self):
        self.assertEqual(self.cursor.index, 5)
        self.assertEqual(self.cursor.board, self.game.board)

    def test_rewind_and_fork(self):
        self.cursor.seek(2)
        alternative = self.cursor.fork()
        play(alternative, "Nc3")
        self.assertEqual(len(alternative.history), 3)
        self.assertEqual(len(self.game.history), 5)
        self.assertNotEqual(alternative.board, self.game.positions[3])

    def test_find_next_and_previous_capture(self):
        self.cursor.seek(0)
        self.assertEqual(self.cursor.next_event("capture", 1).ply, 3)
        self.assertEqual(self.cursor.next_event("capture", 1).ply, 4)
        self.assertEqual(self.cursor.next_event("capture", -1).ply, 3)

    def test_event_missing_keeps_cursor(self):
        self.assertIsNone(self.cursor.next_event("promotion", -1))
        self.assertEqual(self.cursor.index, 5)

    def test_clamped_steps(self):
        self.cursor.seek(0)
        self.cursor.advance(-1)
        self.assertEqual(self.cursor.index, 0)
        self.cursor.advance(100)
        self.assertEqual(self.cursor.index, 5)

    def test_bad_seek_has_no_effect(self):
        with self.assertRaises(ValueError):
            self.cursor.seek(6)
        self.assertEqual(self.cursor.index, 5)


class SearchTests(unittest.TestCase):
    def test_symmetric_initial_assessment(self):
        self.assertEqual(assess(Board.read()).total, 0)

    def test_unopposed_queen_material(self):
        board = Board.read("7k/8/8/8/8/8/Q7/K7 w - - 0 1")
        self.assertEqual(assess(board).material, 900)

    def test_passed_pawn_increases_with_advance(self):
        early = pawn_structure([square("d3")], [], True)
        later = pawn_structure([square("d6")], [], True)
        self.assertGreater(later, early)

    def test_solve_mate_in_one(self):
        g = position("7k/8/5KQ1/8/8/8/8/8 w - - 0 1")
        hint = Explorer(400).investigate(g, 2)
        g.play(hint.line.moves[0])
        self.assertEqual(g.result().reason, "checkmate")

    def test_search_restores_board_and_draw_history(self):
        g = play(Game(), "Nf3", "Nf6")
        fen = g.board.fen()
        moves = g.history.copy()
        keys = g.keys.copy()
        Explorer(35).investigate(g, 4)
        self.assertEqual(g.board.fen(), fen)
        self.assertEqual(g.history, moves)
        self.assertEqual(g.keys, keys)

    def test_tiny_budget_gives_legal_fallback(self):
        g = Game()
        result = Explorer(1).investigate(g, 3)
        self.assertTrue(result.interrupted)
        self.assertEqual(result.depth, 0)
        self.assertEqual(result.nodes, 1)
        self.assertIn(result.line.moves[0], g.moves)

    def test_nominal_depth(self):
        g = Game()
        result = Explorer(100).investigate(g, 1)
        self.assertFalse(result.interrupted)
        self.assertEqual(result.depth, 1)

    def test_search_finished_game(self):
        g = play(Game(), "f3", "e5", "g4", "Qh4")
        result = Explorer(1).investigate(g, 1)
        self.assertFalse(result.line.moves)
        self.assertLess(result.line.value, 0)


class ExtensionChecks(unittest.TestCase):
    def test_empty_depth_counts_origin(self):
        self.assertEqual(profile(Board.read(), 0), Leaves(nodes=1))

    def test_opening_depth_three_statistics(self):
        leaves = profile(Board.read(), 3)
        self.assertEqual(leaves.nodes, 8902)
        self.assertEqual(leaves.captures, 34)
        self.assertEqual(leaves.checks, 12)
        self.assertEqual(leaves.castles, 0)

    def test_subtree_division_totals(self):
        rows = divide(Board.read(), 2)
        self.assertEqual(len(rows), 20)
        self.assertEqual(sum(t.nodes for t in rows.values()), 400)

    def test_rules_agree_when_unchanged(self):
        self.assertIsNone(
            compare_rules(Board.read(), StandardRules(), StandardRules(), 2)
        )

    def test_find_removed_move(self):
        class Limited(StandardRules):
            def moves(self, board):
                return [m for m in super().moves(board) if str(m) != "e2e4"]

        diff = compare_rules(Board.read(), StandardRules(), Limited(), 2)
        self.assertEqual(diff.route, ())
        self.assertEqual(diff.left_only, ("e2e4",))

    def test_find_changed_counter(self):
        class CounterRule(StandardRules):
            def apply(self, board, move):
                next_board = super().apply(board, move)
                return replace(next_board, quiet=next_board.quiet + 1)

        diff = compare_rules(Board.read(), StandardRules(), CounterRule(), 1)
        self.assertTrue(diff.state_changed)
        self.assertEqual(len(diff.route), 1)


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.series = Series(Board.read(), Settings("random", "material", 5))

    def test_each_seed_gets_two_colors(self):
        self.series.simulate(20, 2, True)
        self.assertEqual(
            [x.ticket for x in self.series.samples],
            [Ticket(20, False), Ticket(20, True), Ticket(21, False), Ticket(21, True)],
        )

    def test_simulation_cap_is_unfinished(self):
        self.series.simulate(3, 2, False)
        for s in self.series.samples:
            self.assertEqual(s.score, "*")
            self.assertEqual(s.plies, 5)
            self.assertIsNone(s.first_points)

    def test_replays_match_observations(self):
        self.series.simulate(4, 1, True)
        for i, s in enumerate(self.series.samples):
            game = self.series.replay(i)
            self.assertEqual(game.board.fen(), s.fen)
            self.assertEqual(len(game.history), s.plies)

    def test_repeating_seed_repeats_results(self):
        self.series.simulate(88, 3, True)
        before = self.series.samples.copy()
        self.series.simulate(88, 3, True)
        self.assertEqual(self.series.samples, before)

    def test_finished_position_needs_no_moves(self):
        game = play(Game(), "f3", "e5", "g4", "Qh4")
        series = Series(game.board, self.series.settings).simulate(2, 1, True)
        self.assertEqual(series.samples[0].first_points, 0)
        self.assertEqual(series.samples[1].first_points, 1)
        self.assertEqual(series.samples[0].plies, 0)

    def test_no_points_for_unfinished_games(self):
        self.series.simulate(0, 1, False)
        self.assertIn("0 completed games", " ".join(self.series.lines()))

    def test_invalid_settings(self):
        for args in (("x", "random", 1), ("active", "x", 1), ("random", "active", 0)):
            with self.assertRaises(ValueError):
                Settings(*args)
