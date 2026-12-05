"""Offline checks for the shipped game, using ordinary entry points."""

from dataclasses import dataclass
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from .board import Board
from .cli import perft, load, save
from .game import Game
from .geometry import controllers
from .library import Library
from .notation import read, write
from .players import choose
from .series import Series, Settings


class AuditError(RuntimeError):
    pass


def require(condition, explanation):
    if not condition:
        raise AuditError(explanation)


@dataclass(frozen=True)
class Check:
    name: str
    detail: str


def tree():
    expected = (1, 20, 400, 8902, 197281)
    position = Board.read()
    for depth, wanted in enumerate(expected):
        found = perft(position, depth)
        require(wanted == found, f"Depth {depth}: expected {wanted}, found {found}")
    return Check("Opening move tree", "20, 400, 8,902 and 197,281 legal continuations")


def examine_live(game):
    require(Board.read(game.board.fen()) == game.board, "FEN round trip differs")
    require(
        not game.board.checked(not game.board.white),
        "Previous mover left their king in check",
    )
    require(len(set(game.moves)) == len(game.moves), "Duplicate legal move")
    require(
        len(game.positions) == len(game.history) + 1, "History and positions diverged"
    )
    require(
        sum(game.counts.values()) == len(game.positions),
        "Position occurrence count diverged",
    )
    incoming = controllers(game.board)
    for index, origins in enumerate(incoming):
        for white in (True, False):
            actual = any(game.board.cells[o].isupper() == white for o in origins)
            require(
                actual == game.board.attacked(index, white),
                "Board inspection and engine attacks disagree",
            )


def generated_games():
    count = 0
    for seed in (137, 202, 311):
        game = Game()
        rng = Random(seed)
        for _ in range(50):
            if game.result():
                break
            move = choose(game, "random", rng)
            before = game.board
            game.play(move)
            examine_live(game)
            after = game.board
            game.undo()
            require(before == game.board, "Undo changed initial position")
            game.play(move)
            require(after == game.board, "Replay changed resulting position")
            count += 1
        imported = read(write(game)).game
        require(imported.history == game.history, "PGN round trip changed moves")
        require(imported.positions == game.positions, "PGN round trip changed a board")
    return Check("Play and replay", f"{count} generated half-moves checked")


def terminal_position():
    game = Game()
    for text in ("f3", "e5", "g4", "Qh4"):
        game.play(game.parse(text))
    result = game.result()
    require(
        result and result.score == "0-1" and result.reason == "checkmate",
        "Mate was not recognized",
    )
    require(game.history[-1][1] == "Qh4#", "Notation omitted mate")
    return Check("Adjudication", "legal play ends in checkmate")


def collection():
    game = Game()
    for text in ("e4", "c5", "Nf3", "d6"):
        game.play(game.parse(text))
    with TemporaryDirectory() as folder:
        root = Path(folder)
        save(game, root / "game.json")
        restored = load(root / "game.json")
        require(restored.keys == game.keys, "Saved game lost repetition history")
        with Library(root / "study.db") as db:
            identifier = db.store_game("audit", game)
            db.note(identifier, 2, "Examine this reply")
        with Library(root / "study.db") as db:
            archived = db.load(identifier).game
            require(archived.board == game.board, "Archived move sequence differs")
            require(
                db.notes(identifier).get(2) == "Examine this reply",
                "Annotation missing after reopen",
            )
            next_moves = db.continuations(game.positions[0])
            require(
                [row.move for row in next_moves] == ["e2e4"], "Position lookup differs"
            )
    return Check("Persistence", "save, reload, archived continuation and note verified")


def simulations():
    game = Game()
    for text in ("Nf3", "Nf6", "Ng1", "Ng8"):
        game.play(game.parse(text))
    original = game.history.copy()
    study = Series(game, Settings("random", "active", 12)).simulate(97, 2, True)
    for index, sample in enumerate(study.samples):
        reopened = study.replay(index)
        require(reopened.board.fen() == sample.fen, "Simulation replay diverged")
        require(
            reopened.history[: len(original)] == original,
            "Simulation lost its starting history",
        )
    require(game.history == original, "Simulation altered the live game")
    return Check(
        "Paired simulations", "four seeded games inspected in both color assignments"
    )


def main():
    checks = (tree, generated_games, terminal_position, collection, simulations)
    for check in checks:
        finding = check()
        print(f"PASS {finding.name}: {finding.detail}")
    print(f"{len(checks)} system checks passed")


if __name__ == "__main__":
    main()
