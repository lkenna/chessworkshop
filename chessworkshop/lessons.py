"""Contextual explanations for actual positions selected by the player."""

from dataclasses import dataclass

from .board import square, label
from .geometry import NAMES, between


@dataclass(frozen=True)
class Explanation:
    allowed: bool
    headline: str
    details: tuple

    def lines(self):
        return [self.headline, *self.details]


def explain(game, origin, destination):
    a, b = square(origin), square(destination)
    board = game.board
    p = board.cells[a]
    target = board.cells[b]
    if game.result():
        return Explanation(False, "The game has ended.", (game.result().reason,))
    if a == b:
        return Explanation(False, "Choose a different destination.", ())
    if p == ".":
        return Explanation(False, "The starting square is empty.", ())
    if p.isupper() != board.white:
        return Explanation(False, "It is the other color's turn.", ())
    friendly = target != "." and p.isupper() == target.isupper()
    if friendly:
        return Explanation(False, "Your own piece occupies the destination.", ())
    options = [m for m in game.moves if m.start == a and m.end == b]
    if options:
        messages = [
            "Available notation: " + ", ".join(game.notation(m) for m in options)
        ]
        if target != ".":
            messages.append(
                "Captures the " + NAMES[target.lower()] + " on " + destination + "."
            )
        if p.lower() == "p":
            if abs(a - b) == 16:
                messages.append("The first pawn move may advance two clear squares.")
            if b == board.ep:
                messages.append(
                    "En passant removes the pawn beside the starting square."
                )
            if options[0].promotion:
                messages.append(
                    "A pawn on its last rank must promote to a queen, rook, bishop, or knight."
                )
        if p.lower() == "k" and abs(a - b) == 2:
            messages.append("Castling moves both king and rook in this turn.")
        child = game.rules.apply(board, options[0])
        if child.checked(child.white):
            messages.append("The move gives check.")
        return Explanation(True, "Legal move.", tuple(messages))
    candidates = [m for m in board.candidates() if m.start == a and m.end == b]
    if candidates and all(board.after(m).checked(board.white) for m in candidates):
        if board.checked(board.white):
            return Explanation(False, "That move leaves your king in check.", ())
        return Explanation(False, "That move exposes your king to check.", ())
    if p.lower() == "k" and abs(a - b) == 2 and a // 8 == b // 8:
        return castle_reason(board, a, b)
    if p.lower() == "p":
        return pawn_reason(board, a, b)
    if p.lower() in "brq":
        blockers = [i for i in between(a, b) if board.cells[i] != "."]
        if blockers:
            return Explanation(
                False,
                "The path is blocked.",
                ("First occupied square: " + label(blockers[0]),),
            )
    return Explanation(
        False, "That destination is unavailable for this piece.", (piece_help(p),)
    )


def castle_reason(board, a, b):
    right = "K" if b > a else "Q"
    if not board.white:
        right = right.lower()
    if right not in board.rights:
        return Explanation(False, "This castling right is no longer available.", ())
    if board.checked(board.white):
        return Explanation(False, "You cannot castle while in check.", ())
    direction = 1 if b > a else -1
    home = a + 3 if direction == 1 else a - 4
    blockers = [
        p for p in range(a + direction, home, direction) if board.cells[p] != "."
    ]
    if blockers:
        return Explanation(
            False,
            "There must be empty space between king and rook.",
            ("Occupied: " + ", ".join(label(p) for p in blockers),),
        )
    if board.attacked(a + direction, not board.white):
        return Explanation(
            False, "The king would cross an attacked square.", (label(a + direction),)
        )
    return Explanation(False, "The king cannot castle to that square.", ())


def pawn_reason(board, a, b):
    dy = b // 8 - a // 8
    dx = abs(b % 8 - a % 8)
    forward = 1 if board.white else -1
    if dy * forward <= 0:
        return Explanation(False, "Pawns only advance forward.", ())
    if dx == 0 and board.cells[b] != ".":
        return Explanation(False, "Pawns cannot capture straight ahead.", ())
    if dx == 1 and dy == forward and board.cells[b] == ".":
        return Explanation(
            False,
            "A diagonal pawn move needs a capture or an immediate en passant capture.",
            (),
        )
    if dx == 0 and dy == 2 * forward:
        if a // 8 != (1 if board.white else 6):
            return Explanation(
                False, "A two-square advance needs the pawn's starting rank.", ()
            )
        return Explanation(False, "The pawn cannot jump an occupied square.", ())
    return Explanation(False, "That is outside the pawn's movement pattern.", ())


def piece_help(piece):
    descriptions = {
        "p": "Pawns advance one square and capture one square diagonally forward.",
        "n": "Knights jump two squares along one axis and one along the other.",
        "b": "Bishops slide diagonally until blocked.",
        "r": "Rooks slide along a rank or file until blocked.",
        "q": "Queens slide along ranks, files and diagonals until blocked.",
        "k": "Kings step one square and must avoid attacked destinations.",
    }
    return descriptions[piece.lower()]
