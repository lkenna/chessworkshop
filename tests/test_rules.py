"""Regression checks for chess rules at the public move boundary."""

import unittest

from chessworkshop.board import Board, Move, START, label, square, step
from chessworkshop.cli import perft
from chessworkshop.game import Game


def position(fen):
    return Game(Board.read(fen))


def play(game, *moves):
    for text in moves:
        game.play(game.parse(text))
    return game


class Coordinates(unittest.TestCase):
    def test_square_roundtrip(self):
        for index in range(64):
            self.assertEqual(square(label(index)), index)

    def test_origin(self):
        self.assertEqual(square("a1"), 0)
        self.assertEqual(square("h8"), 63)

    def test_invalid_names(self):
        for name in ("", "a", "a0", "h9", "aa1", "i3", "22", "-1"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                square(name)

    def test_left_and_right_edges_do_not_wrap(self):
        for rank in range(8):
            self.assertIsNone(step(8 * rank, -1, 0))
            self.assertIsNone(step(8 * rank + 7, 1, 0))

    def test_top_and_bottom_edges(self):
        for file in range(8):
            self.assertIsNone(step(file, 0, -1))
            self.assertIsNone(step(file + 56, 0, 1))


class PositionStrings(unittest.TestCase):
    def test_starting_position(self):
        board = Board.read()
        self.assertEqual(board.fen(), START)
        self.assertTrue(board.white)
        self.assertEqual(board.cells.count("."), 32)

    def test_sparse_position_roundtrip(self):
        fen = "8/2k5/8/8/8/3K4/5P2/8 b - - 4 75"
        self.assertEqual(Board.read(fen).fen(), fen)

    def test_side_and_number_after_black_move(self):
        game = play(Game(), "e4", "c5")
        self.assertTrue(game.board.white)
        self.assertEqual(game.board.number, 2)
        self.assertEqual(game.board.ep, square("c6"))

    def test_halfmove_counter(self):
        game = play(Game(), "Nf3", "Nf6")
        self.assertEqual(game.board.quiet, 2)
        play(game, "d4")
        self.assertEqual(game.board.quiet, 0)

    def test_reject_bad_rank(self):
        bad = START.replace("pppppppp", "ppppppp")
        with self.assertRaises(ValueError):
            Board.read(bad)

    def test_reject_unknown_piece(self):
        with self.assertRaises(ValueError):
            Board.read(START.replace("rnbq", "rnxq", 1))

    def test_reject_missing_king(self):
        with self.assertRaises(ValueError):
            Board.read(START.replace("KBNR", "1BNR", 1))

    def test_reject_bad_counters(self):
        for suffix in ("-1 1", "0 0", "x 1"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                Board.read(START[:-3] + suffix)

    def test_position_after_move_is_immutable(self):
        start = Board.read()
        changed = start.after(Move(square("e2"), square("e4")))
        self.assertEqual(start.cells[square("e2")], "P")
        self.assertEqual(changed.cells[square("e2")], ".")
        self.assertEqual(start.fen(), START)


class LegalMoveCounts(unittest.TestCase):
    def test_opening_tree(self):
        board = Board.read()
        for depth, count in enumerate((1, 20, 400, 8902)):
            with self.subTest(depth=depth):
                self.assertEqual(perft(board, depth), count)

    def test_endgame_tree_with_pawn_and_rook(self):
        board = Board.read("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1")
        for depth, count in enumerate((1, 14, 191, 2812)):
            with self.subTest(depth=depth):
                self.assertEqual(perft(board, depth), count)

    def test_castling_and_promotion_tree(self):
        board = Board.read(
            "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1"
        )
        self.assertEqual(perft(board, 1), 6)
        self.assertEqual(perft(board, 2), 264)

    def test_knight_checks_tree(self):
        board = Board.read("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8")
        self.assertEqual(perft(board, 1), 44)
        self.assertEqual(perft(board, 2), 1486)


class PawnRules(unittest.TestCase):
    def test_double_step_sets_target_for_one_halfmove(self):
        game = play(Game(), "e4")
        self.assertEqual(game.board.ep, square("e3"))
        play(game, "Nf6")
        self.assertIsNone(game.board.ep)

    def test_no_jump_over_a_piece(self):
        game = position("7k/8/8/8/8/4n3/4P3/K7 w - - 0 1")
        self.assertNotIn("e2e4", map(str, game.moves))

    def test_captures_do_not_move_straight_forward(self):
        game = position("7k/8/8/3pp3/4P3/8/8/K7 w - - 0 1")
        self.assertIn("e4d5", map(str, game.moves))
        self.assertNotIn("e4e5", map(str, game.moves))

    def test_no_double_from_third_rank(self):
        game = position("7k/8/8/8/8/1P6/8/K7 w - - 0 1")
        self.assertNotIn("b3b5", map(str, game.moves))

    def test_en_passant_removes_the_bypassed_pawn(self):
        game = play(Game(), "e4", "a6", "e5", "d5", "exd6")
        self.assertEqual(game.board.cells[square("d6")], "P")
        self.assertEqual(game.board.cells[square("d5")], ".")
        self.assertEqual(game.board.cells[square("e5")], ".")
        self.assertEqual(game.board.quiet, 0)

    def test_en_passant_cannot_expose_king_along_rank(self):
        g = position("7k/8/8/r4pPK/8/8/8/8 w - f6 0 1")
        self.assertIn("g5f6", map(str, g.board.candidates()))
        self.assertNotIn("g5f6", map(str, g.moves))

    def test_en_passant_expires(self):
        game = play(Game(), "e4", "a6", "e5", "d5", "Nf3", "Nc6")
        self.assertNotIn("e5d6", map(str, game.moves))

    def test_promote_to_every_piece(self):
        for promo in "qrbn":
            with self.subTest(promo=promo):
                game = position("7k/P7/8/8/8/8/8/K7 w - - 0 1")
                play(game, "a7a8" + promo)
                self.assertEqual(game.board.cells[square("a8")], promo.upper())

    def test_black_underpromotion(self):
        game = position("k7/8/8/8/8/8/7p/K7 b - - 0 1")
        play(game, "h1=N")
        self.assertEqual(game.board.cells[square("h1")], "n")

    def test_capture_promotion(self):
        game = position("1r5k/P7/8/8/8/8/8/K7 w - - 0 1")
        play(game, "axb8=R")
        self.assertEqual(game.board.cells[square("b8")], "R")
        self.assertEqual(game.board.quiet, 0)

    def test_no_implicit_queen_in_coordinate_input(self):
        g = position("7k/P7/8/8/8/8/8/K7 w - - 0 1")
        with self.assertRaises(ValueError):
            g.parse("a7a8")


class CastleRules(unittest.TestCase):
    fen = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"

    def test_both_castles_available(self):
        g = position(self.fen)
        self.assertIn("e1g1", map(str, g.moves))
        self.assertIn("e1c1", map(str, g.moves))

    def test_kingside_castle_moves_both_pieces(self):
        g = play(position(self.fen), "O-O")
        self.assertEqual(g.board.cells[square("f1")], "R")
        self.assertEqual(g.board.cells[square("g1")], "K")
        self.assertEqual(g.board.cells[square("h1")], ".")
        self.assertEqual(g.board.rights, "kq")

    def test_black_long_castle(self):
        g = play(position(self.fen.replace(" w ", " b ")), "0-0-0")
        self.assertEqual(g.board.cells[square("d8")], "r")
        self.assertEqual(g.board.cells[square("c8")], "k")
        self.assertEqual(g.board.rights, "KQ")

    def test_cannot_castle_through_check(self):
        g = position("k4r2/8/8/8/8/8/8/4K2R w K - 0 1")
        self.assertNotIn("e1g1", map(str, g.moves))

    def test_cannot_castle_out_of_check(self):
        g = position("k3r3/8/8/8/8/8/8/4K2R w K - 0 1")
        self.assertNotIn("e1g1", map(str, g.moves))

    def test_cannot_castle_into_check(self):
        g = position("k5r1/8/8/8/8/8/8/4K2R w K - 0 1")
        self.assertNotIn("e1g1", map(str, g.moves))

    def test_rook_may_be_attacked(self):
        g = position("k6r/8/8/8/8/8/8/4K2R w K - 0 1")
        self.assertIn("e1g1", map(str, g.moves))

    def test_queenside_needs_empty_b_file(self):
        g = position("7k/8/8/8/8/8/8/RN2K3 w Q - 0 1")
        self.assertNotIn("e1c1", map(str, g.moves))

    def test_castling_rights_stay_lost(self):
        g = play(position(self.fen), "Rh2", "Rh7", "Rh1", "Rh8")
        self.assertEqual(g.board.rights, "Qq")

    def test_corner_rook_capture_removes_both_rights(self):
        g = play(position(self.fen), "Rxa8+")
        self.assertEqual(g.board.rights, "Kk")

    def test_undo_castling_restores_rights_and_rook(self):
        g = play(position(self.fen), "O-O-O")
        g.undo()
        self.assertEqual(g.board.fen(), self.fen)


class KingSafety(unittest.TestCase):
    def test_absolutely_pinned_rook_can_move_along_pin(self):
        g = position("4r2k/8/8/8/8/8/4R3/4K3 w - - 0 1")
        self.assertIn("e2e7", map(str, g.moves))
        self.assertNotIn("e2a2", map(str, g.moves))

    def test_pinned_knight_has_no_legal_moves(self):
        g = position("4r2k/8/8/8/8/8/4N3/4K3 w - - 0 1")
        self.assertFalse(any(m.start == square("e2") for m in g.moves))

    def test_double_check_requires_king_move(self):
        g = position("4r2k/8/8/8/1b6/8/8/R3K3 w - - 0 1")
        self.assertTrue(g.board.checked(True))
        self.assertTrue(all(m.start == square("e1") for m in g.moves))

    def test_king_cannot_step_next_to_enemy_king(self):
        g = position("8/8/8/4k3/8/4K3/P7/8 w - - 0 1")
        self.assertNotIn("e3e4", map(str, g.moves))

    def test_illegal_move_does_not_change_game(self):
        g = Game()
        with self.assertRaises(ValueError):
            g.play(Move(square("e2"), square("e5")))
        self.assertEqual(len(g.history), 0)
        self.assertEqual(g.board.fen(), START)

    def test_knight_checks_jump_blockers(self):
        g = position("7k/8/8/8/8/5n2/4P3/4K3 w - - 0 1")
        self.assertTrue(g.board.checked(True))

    def test_sliders_stop_at_first_blocker(self):
        g = position("4r2k/8/8/8/8/8/4P3/4K3 w - - 0 1")
        self.assertFalse(g.board.checked(True))


class Endings(unittest.TestCase):
    def test_fools_mate(self):
        g = play(Game(), "f3", "e5", "g4", "Qh4")
        self.assertEqual(g.result().score, "0-1")
        self.assertEqual(g.result().reason, "checkmate")
        self.assertEqual(g.history[-1][1], "Qh4#")

    def test_stalemate(self):
        g = position("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
        self.assertEqual(g.result().reason, "stalemate")

    def test_lone_minor(self):
        for minor in "BN":
            g = position(f"7k/8/8/8/8/8/6{minor}1/K7 w - - 0 1")
            self.assertEqual(g.result().reason, "insufficient material")

    def test_same_color_bishops(self):
        g = position("7k/8/8/8/4b3/8/2B5/K7 w - - 0 1")
        self.assertEqual(g.result().reason, "insufficient material")

    def test_opposite_bishops_can_continue(self):
        g = position("7k/8/8/8/3b4/8/2B5/K7 w - - 0 1")
        self.assertIsNone(g.result())

    def test_two_knights_do_not_force_automatic_draw(self):
        g = position("7k/8/8/8/8/8/NN6/K7 w - - 0 1")
        self.assertIsNone(g.result())

    def test_repetition_claim_and_undo(self):
        g = Game()
        sequence = ("Nf3", "Nf6", "Ng1", "Ng8")
        play(g, *sequence, *sequence)
        self.assertIn("threefold repetition", g.claims())
        self.assertIsNone(g.result())
        g.claim()
        self.assertEqual(g.result().reason, "threefold repetition")
        g.undo()
        self.assertIsNone(g.result())

    def test_fivefold_is_automatic(self):
        g = Game()
        for _ in range(4):
            play(g, "Nf3", "Nf6", "Ng1", "Ng8")
        self.assertEqual(g.result().reason, "fivefold repetition")

    def test_unusable_ep_does_not_change_position_identity(self):
        g = play(Game(), "e4")
        stripped = position(g.board.fen().replace(" e3 ", " - "))
        self.assertEqual(g.keys[-1], stripped.keys[-1])

    def test_usable_ep_changes_position_identity(self):
        g = play(Game(), "e4", "a6", "e5", "d5")
        stripped = position(g.board.fen().replace(" d6 ", " - "))
        self.assertNotEqual(g.keys[-1], stripped.keys[-1])

    def test_fifty_move_claim(self):
        g = position("7k/8/8/8/8/8/R7/K7 w - - 100 56")
        self.assertIn("fifty-move rule", g.claims())
        g.claim()
        self.assertEqual(g.result().score, "1/2-1/2")

    def test_seventy_five_moves_automatic(self):
        g = position("7k/8/8/8/8/8/R7/K7 w - - 150 90")
        self.assertEqual(g.result().reason, "seventy-five-move rule")

    def test_checkmate_precedes_move_counter(self):
        g = position("7k/6Q1/6K1/8/8/8/8/8 b - - 150 90")
        self.assertEqual(g.result().reason, "checkmate")

    def test_premature_claim_is_rejected(self):
        with self.assertRaises(ValueError):
            Game().claim()
