"""Observable facts about a game, derived from its actual moves."""

from collections import Counter
from dataclasses import dataclass, field

from .board import label
from .geometry import NAMES, controllers, pins
from .players import VALUES


@dataclass(frozen=True)
class Inventory:
    white: Counter
    black: Counter

    @classmethod
    def count(cls, board):
        white = Counter()
        black = Counter()
        for p in board.cells:
            if p != ".":
                (white if p.isupper() else black)[p.upper()] += 1
        return cls(white, black)

    def value(self, white):
        pieces = self.white if white else self.black
        return sum(VALUES[p] * count for p, count in pieces.items())

    @property
    def balance(self):
        return self.value(True) - self.value(False)

    def lines(self):
        result = []
        for white in (True, False):
            color = "White" if white else "Black"
            bag = self.white if white else self.black
            text = ", ".join(f"{bag[p]} {NAMES[p.lower()]}" for p in "KQRBNP" if bag[p])
            result.append(f"{color}: {text}")
        result.append(f"Material margin (pawn units): {self.balance/100:+.1f}")
        return result


@dataclass(frozen=True)
class Moment:
    ply: int
    number: int
    white: bool
    san: str
    origin: int
    destination: int
    piece: str
    captured: str
    promotion: str
    check: bool
    castle: bool
    passing: bool
    balance: int

    @classmethod
    def from_game(cls, game, index):
        before = game.positions[index]
        after = game.positions[index + 1]
        move, san = game.history[index]
        piece = before.cells[move.start]
        captured = before.cells[move.end]
        passing = (
            piece.lower() == "p" and captured == "." and move.start % 8 != move.end % 8
        )
        if passing:
            captured = "p" if before.white else "P"
        return cls(
            index + 1,
            before.number,
            before.white,
            san,
            move.start,
            move.end,
            piece,
            captured,
            move.promotion,
            after.checked(after.white),
            piece.lower() == "k" and abs(move.start - move.end) == 2,
            passing,
            Inventory.count(after).balance,
        )

    def tags(self):
        values = []
        if self.captured != ".":
            values.append("capture")
        if self.check:
            values.append("check")
        if self.promotion:
            values.append("promotion")
        if self.castle:
            values.append("castle")
        if self.passing:
            values.append("en passant")
        return values

    def describe(self):
        turn = f"{self.number}{'.' if self.white else '...'}"
        text = f"{turn} {self.san} ({label(self.origin)} to {label(self.destination)})"
        if self.captured != ".":
            text += " takes " + NAMES[self.captured.lower()]
        if self.promotion:
            text += " promotes to " + NAMES[self.promotion]
        return text


@dataclass
class SideStats:
    turns: int = 0
    checks: int = 0
    castles: int = 0
    captures: Counter = field(default_factory=Counter)
    promotions: Counter = field(default_factory=Counter)
    movers: Counter = field(default_factory=Counter)
    arrivals: Counter = field(default_factory=Counter)

    def accept(self, moment):
        self.turns += 1
        self.checks += int(moment.check)
        self.castles += int(moment.castle)
        self.movers[moment.piece.upper()] += 1
        self.arrivals[moment.destination] += 1
        if moment.captured != ".":
            self.captures[moment.captured.upper()] += 1
        if moment.promotion:
            self.promotions[moment.promotion.upper()] += 1

    @property
    def taken_value(self):
        return sum(VALUES[p] * n for p, n in self.captures.items())

    def lines(self):
        return [
            f"Moves {self.turns}, checks {self.checks}, castles {self.castles}",
            f"Captured pieces {sum(self.captures.values())} worth {self.taken_value/100:g} pawns",
            f"Promotions {sum(self.promotions.values())}",
            "Moves by piece: " + ", ".join(f"{p} {self.movers[p]}" for p in "KQRBNP"),
        ]


class ScoreSheet:
    def __init__(self, game):
        self.moments = []
        self.white = SideStats()
        self.black = SideStats()
        self.opening = Inventory.count(game.positions[0])
        self.closing = Inventory.count(game.board)
        for index in range(len(game.history)):
            moment = Moment.from_game(game, index)
            self.moments.append(moment)
            (self.white if moment.white else self.black).accept(moment)

    def find(self, tag=None, piece=None, square=None, white=None):
        result = []
        for m in self.moments:
            if tag is not None and tag not in m.tags():
                continue
            if piece is not None and piece.upper() != m.piece.upper():
                continue
            if square is not None and square not in (m.origin, m.destination):
                continue
            if white is not None and white != m.white:
                continue
            result.append(m)
        return result

    def swings(self):
        previous = self.opening.balance
        changes = []
        for m in self.moments:
            if previous != m.balance:
                changes.append((m, m.balance - previous))
            previous = m.balance
        return sorted(changes, key=lambda item: -abs(item[1]))

    def lines(self):
        output = ["White", *self.white.lines(), "Black", *self.black.lines()]
        swings = self.swings()
        if swings:
            m, delta = swings[0]
            output.append(
                f"Largest single material change: {m.describe()}, {delta/100:+g} for White"
            )
        return output


def control_map(board):
    table = controllers(board)
    lines = ["Control balance by square (+ White, - Black)"]
    for rank in range(7, -1, -1):
        counts = []
        for file in range(8):
            targets = table[8 * rank + file]
            white = sum(board.cells[i].isupper() for i in targets)
            balance = 2 * white - len(targets)
            counts.append(f"{balance:+2d}" if balance else " .")
        lines.append(f"{rank+1} " + " ".join(counts))
    lines.append("   a  b  c  d  e  f  g  h")
    return lines


def exposed(board):
    table = controllers(board)
    targets = []
    for i, p in enumerate(board.cells):
        if p == "." or p.lower() == "k":
            continue
        friends = [j for j in table[i] if board.cells[j].isupper() == p.isupper()]
        enemies = [j for j in table[i] if board.cells[j].isupper() != p.isupper()]
        if enemies and not friends:
            targets.append((i, p, enemies))
    return targets


def inspect_position(board):
    lines = Inventory.count(board).lines()
    lines.extend(control_map(board))
    for white in (True, False):
        for pinned, attacker in pins(board, white).items():
            lines.append(f"{label(pinned)} pinned by {label(attacker)}")
    for i, p, attackers in exposed(board):
        sources = ", ".join(label(a) for a in attackers)
        lines.append(
            f"{label(i)} {NAMES[p.lower()]} attacked from {sources} with no geometric defender"
        )
    return lines
