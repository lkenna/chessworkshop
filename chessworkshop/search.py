"""A small, original alpha-beta player with a predictable work budget.

The search uses the game's active rules and complete line history. A player
may claim an available draw, so its value is a lower bound for that turn.
"""

from dataclasses import dataclass

from .players import VALUES

MATE_SCORE = 1000000


@dataclass(frozen=True)
class Assessment:
    material: int
    pawns: int
    development: int
    activity: int
    king: int

    @property
    def total(self):
        return self.material + self.pawns + self.development + self.activity + self.king

    def lines(self):
        return [
            f"Material {self.material:+d}",
            f"Pawn structure {self.pawns:+d}",
            f"Development {self.development:+d}",
            f"Piece activity {self.activity:+d}",
            f"King position {self.king:+d}",
            f"Total {self.total:+d} (100 points = one pawn, positive favors White)",
        ]


def pawn_structure(pawns, enemy, white):
    files = [[] for _ in range(8)]
    for spot in pawns:
        files[spot % 8].append(spot // 8)
    forward = 1 if white else -1
    points = 0
    for file, ranks in enumerate(files):
        if len(ranks) > 1:
            points -= 12 * (len(ranks) - 1)
        for rank in ranks:
            relative = rank if white else 7 - rank
            points += 3 * relative
            isolated = not any(files[f] for f in (file - 1, file + 1) if 0 <= f < 8)
            if isolated:
                points -= 8
            passed = not any(
                abs(spot % 8 - file) <= 1 and (spot // 8 - rank) * forward > 0
                for spot in enemy
            )
            if passed:
                points += 3 * relative * relative
            for f in (file - 1, file + 1):
                if 0 <= f < 8 and rank - forward in files[f]:
                    points += 5
                    break
    return points


def assess(board):
    material = development = activity = king = 0
    pawns = {True: [], False: []}
    phase = sum(VALUES[p.upper()] for p in board.cells if p.lower() in "nbrq")
    for spot, piece in enumerate(board.cells):
        if piece == ".":
            continue
        white = piece.isupper()
        sign = 1 if white else -1
        kind = piece.upper()
        rank = spot // 8 if white else 7 - spot // 8
        file = spot % 8
        centered = 14 - abs(2 * file - 7) - abs(2 * rank - 7)
        material += sign * VALUES[kind]
        if kind == "P":
            pawns[white].append(spot)
        elif kind in "NB":
            development += sign * (12 if rank > 0 else 0)
            activity += sign * centered * 2
        elif kind == "R":
            activity += sign * (15 if rank == 6 else 0)
        elif kind == "K":
            if phase <= 1600:
                king += sign * 2 * centered
            elif file in (1, 2, 6) and rank == 0:
                king += sign * 18
            else:
                king -= sign * rank * 9
    pawn_score = pawn_structure(pawns[True], pawns[False], True) - pawn_structure(
        pawns[False], pawns[True], False
    )
    return Assessment(material, pawn_score, development, activity, king)


@dataclass(frozen=True)
class Line:
    value: int
    moves: tuple


@dataclass(frozen=True)
class SearchResult:
    line: Line
    depth: int
    nodes: int
    interrupted: bool

    def describe(self):
        moves = " ".join(str(m) for m in self.line.moves)
        return f"Depth {self.depth}, {self.nodes} positions, turn score {self.line.value:+d}: {moves}"


class OutOfNodes(Exception):
    pass


def priority(board, move):
    mover = board.cells[move.start].upper()
    target = board.cells[move.end].upper()
    if mover == "P" and move.start % 8 != move.end % 8 and target == ".":
        target = "P"
    value = 0
    if target != ".":
        value = 10 * VALUES[target] - VALUES[mover]
    if move.promotion:
        value += 10 * VALUES[move.promotion.upper()]
    return value


class Explorer:
    def __init__(self, budget=2000):
        if budget < 1:
            raise ValueError("Search needs at least one node")
        self.budget = budget
        self.nodes = 0

    def visit(self, game, remaining, alpha, beta, ply):
        if self.nodes >= self.budget:
            raise OutOfNodes
        self.nodes += 1
        ending = game.result()
        if ending:
            if ending.reason == "checkmate":
                return Line(-MATE_SCORE + ply, ())
            return Line(0, ())
        if remaining == 0:
            value = assess(game.board).total * (1 if game.board.white else -1)
            if game.claims():
                value = max(0, value)
            return Line(value, ())
        best = Line(0 if game.claims() else -MATE_SCORE, ())
        for move in sorted(
            game.moves, key=lambda m: priority(game.board, m), reverse=True
        ):
            game.play(move)
            try:
                child = self.visit(game, remaining - 1, -beta, -alpha, ply + 1)
            finally:
                game.undo()
            value = -child.value
            if value > best.value:
                best = Line(value, (move,) + child.moves)
            alpha = max(alpha, best.value)
            if alpha >= beta:
                break
        return best

    def investigate(self, game, depth):
        if not 1 <= depth <= 6:
            raise ValueError("Search depth must be 1–6")
        self.nodes = 0
        if game.result():
            line = self.visit(game, 0, -MATE_SCORE, MATE_SCORE, 0)
            return SearchResult(line, 0, self.nodes, False)
        default = game.moves[0]
        initial = assess(game.board).total * (1 if game.board.white else -1)
        best = Line(initial, (default,))
        completed = 0
        for d in range(1, depth + 1):
            try:
                trial = self.visit(game, d, -MATE_SCORE, MATE_SCORE, 0)
            except OutOfNodes:
                return SearchResult(best, completed, self.nodes, True)
            best = trial
            completed = d
            if abs(best.value) >= MATE_SCORE - d:
                break
        return SearchResult(best, completed, self.nodes, False)
