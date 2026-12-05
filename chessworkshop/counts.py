"""Move-tree diagnostics for checking changes to piece and power rules."""

from dataclasses import dataclass
from time import perf_counter

from .game import StandardRules


@dataclass
class Leaves:
    nodes: int = 0
    captures: int = 0
    en_passant: int = 0
    castles: int = 0
    promotions: int = 0
    checks: int = 0
    mates: int = 0

    def include(self, other):
        self.nodes += other.nodes
        self.captures += other.captures
        self.en_passant += other.en_passant
        self.castles += other.castles
        self.promotions += other.promotions
        self.checks += other.checks
        self.mates += other.mates

    def describe(self):
        return (
            f"{self.nodes} positions, {self.captures} captures, "
            f"{self.en_passant} en passant, {self.castles} castles, "
            f"{self.promotions} promotions, {self.checks} checks, {self.mates} mates"
        )


def classify(before, move, after, rules):
    piece = before.cells[move.start].lower()
    passing = piece == "p" and move.end == before.ep and move.start % 8 != move.end % 8
    capture = before.cells[move.end] != "." or passing
    castle = piece == "k" and abs(move.end - move.start) == 2
    check = after.checked(after.white)
    mate = check and not rules.moves(after)
    return Leaves(
        1,
        int(capture),
        int(passing),
        int(castle),
        int(bool(move.promotion)),
        int(check),
        int(mate),
    )


def profile(board, depth, rules=None):
    if depth < 0:
        raise ValueError("Depth cannot be negative")
    rules = rules or StandardRules()
    if depth == 0:
        return Leaves(nodes=1)
    total = Leaves()
    for move in rules.moves(board):
        after = rules.apply(board, move)
        if depth == 1:
            total.include(classify(board, move, after, rules))
        else:
            total.include(profile(after, depth - 1, rules))
    return total


def divide(board, depth, rules=None):
    if depth < 1:
        raise ValueError("Divide needs at least one half-move")
    rules = rules or StandardRules()
    results = {}
    for move in rules.moves(board):
        after = rules.apply(board, move)
        results[str(move)] = (
            classify(board, move, after, rules)
            if depth == 1
            else profile(after, depth - 1, rules)
        )
    return results


def count_report(board, depth):
    start = perf_counter()
    rows = divide(board, depth)
    total = Leaves()
    for move, tally in sorted(rows.items()):
        print(f"{move}  {tally.describe()}")
        total.include(tally)
    print("Total:", total.describe())
    seconds = perf_counter() - start
    print(f"Elapsed: {seconds:.3f} seconds")
    return total


@dataclass(frozen=True)
class Divergence:
    route: tuple
    left_only: tuple
    right_only: tuple
    state_changed: bool


def compare_rules(board, left, right, depth):
    """Find the first differing legal action or state, breadth first."""
    if depth < 1:
        raise ValueError("Comparison depth must be positive")
    frontier = [(board, ())]
    for _ in range(depth):
        following = []
        for current, path in frontier:
            a = {str(m): m for m in left.moves(current)}
            b = {str(m): m for m in right.moves(current)}
            if a.keys() != b.keys():
                return Divergence(
                    path,
                    tuple(sorted(a.keys() - b.keys())),
                    tuple(sorted(b.keys() - a.keys())),
                    False,
                )
            for key in sorted(a):
                first = left.apply(current, a[key])
                second = right.apply(current, b[key])
                if first != second:
                    return Divergence(path + (key,), (), (), True)
                following.append((first, path + (key,)))
        frontier = following
    return None
