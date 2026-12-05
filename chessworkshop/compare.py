"""Compare two candidate moves from the user's actual board.

The two continuation games receive the same seed and the same players. Their
moves can consume randomness differently after the first decision, so sample
outcomes describe those players rather than proving a move objectively best.
"""

from collections import Counter
from dataclasses import dataclass
from random import Random
from statistics import median

from .analysis import Inventory
from .series import Settings


@dataclass(frozen=True)
class Branch:
    first_move: str
    score: str
    reason: str
    final_position: str
    plies: int
    balance: int

    def points_for(self, white):
        if self.score == "*":
            return None
        score = {"1-0": 1, "0-1": 0, "1/2-1/2": 0.5}[self.score]
        return score if white else 1 - score


@dataclass(frozen=True)
class PairOfMoves:
    seed: int
    left: Branch
    right: Branch

    def difference(self, white):
        before = self.left.points_for(white)
        after = self.right.points_for(white)
        if before is None or after is None:
            return None
        return after - before


class Comparison:
    def __init__(self, game, first, second, settings):
        if game.result():
            raise ValueError("Choose a position with an ongoing game")
        self.start = game.fork()
        self.first = game.parse(first)
        self.second = game.parse(second)
        if self.first == self.second:
            raise ValueError("Choose two different moves")
        self.settings = settings
        self.results = []

    def branch(self, move, seed):
        from .cli import finish

        game = self.start.fork()
        game.play(move)
        settings = self.settings
        result = finish(
            game, Random(seed), settings.first, settings.second, settings.limit
        )
        observation = Branch(
            str(move),
            result.score,
            result.reason,
            game.board.fen(),
            len(game.history) - len(self.start.history),
            Inventory.count(game.board).balance,
        )
        return game, observation

    def run(self, seed, count):
        if not 1 <= count <= 1000:
            raise ValueError("Choose between 1 and 1000 pairs")
        samples = []
        for i in range(count):
            _, left = self.branch(self.first, seed + i)
            _, right = self.branch(self.second, seed + i)
            samples.append(PairOfMoves(seed + i, left, right))
        self.results = samples
        return self

    def revisit(self, index, right):
        pair = self.results[index]
        expected = pair.right if right else pair.left
        game, observation = self.branch(self.second if right else self.first, pair.seed)
        if expected != observation:
            raise RuntimeError("Comparison replay differs from original sample")
        return game

    def changes(self):
        return [
            i
            for i, pair in enumerate(self.results)
            if pair.left.score != pair.right.score
        ]

    def report(self):
        if not self.results:
            return ["No paired continuations yet."]
        color = self.start.board.white
        lines = [f"{len(self.results)} pairs • first seed {self.results[0].seed}"]
        for right, move in ((False, self.first), (True, self.second)):
            branches = [p.right if right else p.left for p in self.results]
            points = [
                b.points_for(color) for b in branches if b.points_for(color) is not None
            ]
            endings = Counter(b.reason for b in branches)
            balance = median(b.balance * (1 if color else -1) for b in branches)
            lines.append(
                f"{self.start.notation(move)}: {sum(points):g} points from "
                f"{len(points)} completed games; median material margin {balance/100:+g} pawns"
            )
            lines.append(
                "  "
                + ", ".join(f"{reason} {count}" for reason, count in endings.items())
            )
        paired = [p.difference(color) for p in self.results]
        finished = [p for p in paired if p is not None]
        lines.append(
            f"Both completed in {len(finished)} pairs; second move improved the score in "
            f"{sum(value>0 for value in finished)} and reduced it in {sum(value<0 for value in finished)}."
        )
        return lines


def interactive(game, white, black, limit, rng):
    from .review import run

    first = input("First candidate move> ")
    second = input("Second candidate move> ")
    count = int(input("Number of seed pairs> "))
    trial = Comparison(game, first, second, Settings(white, black, limit))
    trial.run(rng.getrandbits(32), count)
    print("\n".join(trial.report()))
    while True:
        entry = (
            input("Inspect pair NUMBER left/right, changes, or exit> ").strip().lower()
        )
        if entry in ("exit", "q", "quit"):
            return
        if entry == "changes":
            print(", ".join(str(i + 1) for i in trial.changes()) or "No result changed")
            continue
        pair = entry.split()
        if (
            len(pair) != 2
            or not pair[0].isdecimal()
            or pair[1] not in ("left", "right")
        ):
            print("Example: 1 left")
            continue
        index = int(pair[0]) - 1
        if not 0 <= index < len(trial.results):
            print("Pair number out of range")
            continue
        run(trial.revisit(index, pair[1] == "right"))
