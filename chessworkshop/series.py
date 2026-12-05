"""Seeded series, color-swapped matches and inspection of individual results."""

from collections import Counter
from dataclasses import dataclass
from random import Random
from statistics import median

from .game import Game
from .players import STYLES


@dataclass(frozen=True)
class Settings:
    first: str
    second: str
    limit: int

    def __post_init__(self):
        if self.first not in STYLES or self.second not in STYLES:
            raise ValueError("Unknown computer player")
        if not 1 <= self.limit <= 10000:
            raise ValueError("Choose a limit between 1 and 10000 half-moves")


@dataclass(frozen=True)
class Ticket:
    seed: int
    swapped: bool

    def players(self, settings):
        if self.swapped:
            return settings.second, settings.first
        return settings.first, settings.second


@dataclass(frozen=True)
class Sample:
    ticket: Ticket
    score: str
    reason: str
    plies: int
    fen: str
    captures: int
    checks: int
    promotions: int

    @property
    def first_points(self):
        if self.score == "*":
            return None
        score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}[self.score]
        return 1 - score if self.ticket.swapped else score

    @classmethod
    def observe(cls, ticket, game, result):
        captures = sum("x" in name for _, name in game.history)
        checks = sum(name.endswith(("+", "#")) for _, name in game.history)
        promotions = sum(bool(m.promotion) for m, _ in game.history)
        return cls(
            ticket,
            result.score,
            result.reason,
            len(game.history),
            game.board.fen(),
            captures,
            checks,
            promotions,
        )


def run_one(initial, settings, ticket, rules=None):
    from .cli import finish

    game = initial.fork() if isinstance(initial, Game) else Game(initial, rules)
    white, black = ticket.players(settings)
    outcome = finish(game, Random(ticket.seed), white, black, settings.limit)
    return game, Sample.observe(ticket, game, outcome)


class Series:
    def __init__(self, initial, settings, rules=None):
        self.initial = initial.fork() if isinstance(initial, Game) else initial
        self.settings = settings
        self.rules = rules
        self.samples = []

    def simulate(self, first_seed, count, paired):
        if count < 1:
            raise ValueError("Choose at least one starting seed")
        self.samples = []
        for seed in range(first_seed, first_seed + count):
            for swapped in ((False, True) if paired else (False,)):
                _, observed = run_one(
                    self.initial, self.settings, Ticket(seed, swapped), self.rules
                )
                self.samples.append(observed)
        return self

    def replay(self, index):
        expected = self.samples[index]
        game, observed = run_one(
            self.initial, self.settings, expected.ticket, self.rules
        )
        if observed != expected:
            raise ValueError("Replay differs from sampled game")
        return game

    def select(self, score=None, reason=None, min_length=0):
        return [
            i
            for i, s in enumerate(self.samples)
            if (score is None or s.score == score)
            and (reason is None or s.reason == reason)
            and s.plies >= min_length
        ]

    def totals(self):
        return Counter(s.score for s in self.samples)

    def lines(self):
        if not self.samples:
            return ["No games."]
        counts = self.totals()
        completed = [s for s in self.samples if s.first_points is not None]
        total_points = sum(s.first_points for s in completed)
        reasons = Counter(s.reason for s in self.samples)
        return [
            f"{len(self.samples)} games from seed {self.samples[0].ticket.seed}",
            f"White wins {counts['1-0']}, Black wins {counts['0-1']}, "
            f"draws {counts['1/2-1/2']}, unfinished {counts['*']}",
            f"Player A ({self.settings.first}): {total_points:g} points in {len(completed)} completed games",
            f"Median length: {median(s.plies for s in self.samples):g} half-moves",
            f"Checks: {sum(s.checks for s in self.samples)}, "
            f"captures: {sum(s.captures for s in self.samples)}, "
            f"promotions: {sum(s.promotions for s in self.samples)}",
            "Endings: " + ", ".join(f"{reason} {n}" for reason, n in reasons.items()),
        ]


def review_series(series):
    from .review import run

    print("\n".join(series.lines()))
    while True:
        try:
            entry = input("Game number to inspect, list, or exit> ").strip().lower()
        except EOFError:
            return
        if entry in ("q", "exit", "quit"):
            return
        if entry == "list":
            for i, s in enumerate(series.samples, 1):
                side = "Black" if s.ticket.swapped else "White"
                print(f"{i}: A as {side}, seed {s.ticket.seed}, {s.score} {s.reason}")
        elif entry.isdecimal() and 1 <= int(entry) <= len(series.samples):
            run(series.replay(int(entry) - 1))
        else:
            print("Choose a listed game number")
