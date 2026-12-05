"""Explore a played game without changing the live position."""

from .analysis import ScoreSheet, inspect_position
from .board import square
from .geometry import describe_square
from .game import Game


class Cursor:
    def __init__(self, game):
        self.game = game
        self.index = len(game.history)
        self.sheet = ScoreSheet(game)

    @property
    def board(self):
        return self.game.positions[self.index]

    def seek(self, index):
        if not 0 <= index < len(self.game.positions):
            raise ValueError(f"Choose a half-move from 0 to {len(self.game.history)}")
        self.index = index
        return self.board

    def advance(self, direction):
        return self.seek(max(0, min(len(self.game.history), self.index + direction)))

    def fork(self):
        child = Game(self.game.positions[0], self.game.rules)
        for move, _ in self.game.history[: self.index]:
            child.play(move)
        return child

    def next_event(self, tag, direction):
        filtered = self.sheet.find(tag=tag)
        if direction < 0:
            filtered = reversed(filtered)
        for event in filtered:
            if (event.ply - self.index) * direction > 0:
                self.index = event.ply
                return event
        return None


def run(game):
    from .cli import display

    cursor = Cursor(game)
    print(
        "Review: next, back, first, last, jump N, capture, check, stats, inspect e4, fork, exit"
    )
    while True:
        display(cursor.board)
        print(f"Half-move {cursor.index}/{len(game.history)}")
        if cursor.index:
            print(cursor.sheet.moments[cursor.index - 1].describe())
        try:
            tokens = input("review> ").strip().lower().split()
        except EOFError:
            return game
        if not tokens:
            continue
        cmd = tokens[0]
        try:
            if cmd in ("exit", "q"):
                return game
            if cmd == "fork":
                return cursor.fork()
            if cmd == "next":
                cursor.advance(1)
            elif cmd == "back":
                cursor.advance(-1)
            elif cmd == "first":
                cursor.seek(0)
            elif cmd == "last":
                cursor.seek(len(game.history))
            elif cmd == "jump" and len(tokens) == 2:
                cursor.seek(int(tokens[1]))
            elif cmd in ("capture", "check", "castle", "promotion"):
                event = cursor.next_event(cmd, 1)
                if event is None:
                    print("No later matching move")
            elif cmd == "stats":
                print("\n".join(inspect_position(cursor.board)))
            elif cmd == "inspect" and len(tokens) == 2:
                print("\n".join(describe_square(cursor.fork(), square(tokens[1]))))
            else:
                print("Unknown review command")
        except ValueError as exc:
            print(exc)
