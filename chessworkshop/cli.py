"""A single terminal entry point for play, experiments and verification."""

import argparse
import sys
from collections import Counter
import json
from pathlib import Path
from random import Random
from secrets import randbits
from tempfile import NamedTemporaryFile
import os

from .board import Board, START, square
from .analysis import ScoreSheet, inspect_position
from .geometry import describe_square
from . import notation, review, position
from .series import Series, Settings, review_series
from .game import Game, Result
from .players import choose, STYLES

SAVE = Path(".chessworkshop/game.json")


def display(board):
    print()
    for y in range(7, -1, -1):
        print(y + 1, " ".join(board.cells[y * 8 : y * 8 + 8]))
    print("  a b c d e f g h")
    print(
        ("White" if board.white else "Black")
        + " to move"
        + (" • check" if board.checked(board.white) else "")
    )


def save(game, path):
    data = dict(
        version=1,
        start=game.positions[0].fen(),
        moves=[str(m) for m, name in game.history],
        claimed=game.declared is not None,
        intended=str(game.intended) if game.intended else None,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(data, f)
    os.replace(f.name, path)


def load(path):
    data = json.loads(path.read_text())
    if data["version"] != 1:
        raise ValueError("Unknown save version")
    game = Game(Board.read(data["start"]))
    for entry in data["moves"]:
        game.play(game.parse(entry))
    if data["claimed"]:
        game.claim(game.parse(data["intended"]) if data.get("intended") else None)
    return game


def perft(board, depth):
    if depth == 0:
        return 1
    if depth == 1:
        return sum(1 for _ in board.legal())
    return sum(perft(board.after(move), depth - 1) for move in board.legal())


def finish(game, rng, white, black, limit):
    for _ in range(limit):
        if game.result():
            return game.result()
        if game.claims():
            game.claim()
            return game.result()
        game.play(choose(game, white if game.board.white else black, rng))
    return game.result() or Result("*", "simulation limit")


def batch(board, count, seed, white, black, limit, show_moves=False):
    summary = Counter()
    print(f"{count} games • first seed {seed} • White {white} vs Black {black}")
    for i in range(count):
        game = board.fork() if isinstance(board, Game) else Game(board)
        result = finish(game, Random(seed + i), white, black, limit)
        summary[(result.score, result.reason)] += 1
        print(
            f"{seed+i}: {result.score} ({result.reason}), {len(game.history)} half-moves"
        )
        if show_moves:
            print(" ".join(notation.moves_text(game)))
    print("Totals")
    for (score, reason), n in sorted(summary.items()):
        print(f"  {score} {reason}: {n}")


HELP = """Enter a move like e4, Nf3 or e2e4. Castle with O-O or O-O-O.
Promote with e7e8q (q/r/b/n). Uppercase pieces are White.
moves      show legal choices       bot        let the computer move once
auto       finish this position     simulate   sample 5 games without changing the board
history    show played moves        undo       take back one half-move
save/load  store or restore game    claim      claim an available draw
new        reset to starting board  fen        show position string
inspect e4 explain a square         stats      inspect the current position
why e2 e4  explain a move           compare    simulate two candidate moves
edit       set up a position        series     compare computers with colors swapped
hint       examine a short line     archive    keep and inspect your games
review     browse or fork the game  report     summarize the played game
pgn        print portable notation  quit       leave                    help       show commands"""


def interactive(args):
    game = Game(Board.read(args.fen))
    rng = Random(args.seed)
    from .session import create_seat

    seat = create_seat(args.opponent, args.side)
    print("Chess Workshop")
    print(
        "Enter a move like e4 or e2e4. Type moves for legal moves, help for commands, or quit."
    )
    if seat:
        print(f"You play {args.side} against the {seat.opponent} computer.")
    else:
        print(
            "Local two-player board. Type bot to give the current turn to the computer."
        )
    while True:
        if seat:
            reply = seat.reply(game, rng)
            if reply:
                print(reply)
        display(game.board)
        result = game.result()
        if result:
            print(result.score, result.reason)
        try:
            entry = input("chess> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        cmd = entry.lower()
        try:
            if cmd in ("quit", "exit", "q"):
                return
            if cmd == "help":
                print(HELP)
            elif cmd == "moves":
                print(" ".join(game.notation(m) for m in game.moves))
            elif cmd == "new":
                game = Game(Board.read(args.fen))
            elif cmd.startswith("inspect "):
                print("\n".join(describe_square(game, square(cmd[8:].strip()))))
            elif cmd == "stats":
                print("\n".join(inspect_position(game.board)))
            elif cmd == "report":
                print("\n".join(ScoreSheet(game).lines()))
            elif cmd.startswith("why "):
                from .lessons import explain

                parts = cmd.split()
                if len(parts) != 3:
                    raise ValueError("Use why e2 e4")
                print("\n".join(explain(game, *parts[1:]).lines()))
            elif cmd == "compare":
                from .compare import interactive as compare

                compare(game, args.white, args.black, args.limit, rng)
            elif cmd == "hint":
                from .search import Explorer

                print(Explorer(800).investigate(game, 2).describe())
            elif cmd == "archive":
                from .library import Library, menu

                with Library(SAVE.parent / "archive.db") as db:
                    menu(db, game)
            elif cmd == "edit":
                initial = position.edit(game.board)
                if initial is not None:
                    game = Game(initial)
            elif cmd == "series":
                study = Series(game, Settings(args.white, args.black, args.limit))
                review_series(study.simulate(rng.getrandbits(32), 3, True))
            elif cmd == "review":
                game = review.run(game)
            elif cmd == "pgn":
                print(notation.write(game))
            elif cmd == "fen":
                print(game.board.fen())
            elif cmd == "save":
                save(game, SAVE)
                print("Saved", SAVE)
            elif cmd == "load":
                game = load(SAVE)
            elif cmd == "undo":
                if seat:
                    seat.take_back(game)
                else:
                    game.undo()
            elif cmd == "history":
                print(" ".join(name for _, name in game.history) or "No moves yet")
            elif cmd == "simulate":
                batch(
                    game,
                    5,
                    rng.getrandbits(32),
                    args.white,
                    args.black,
                    args.limit,
                )
            elif cmd.startswith("claim "):
                game.claim(game.parse(entry.split(None, 1)[1]))
            elif cmd == "claim":
                game.claim()
            elif cmd == "auto":
                r = finish(game, rng, args.white, args.black, args.limit)
                print(r.score, r.reason)
            elif not result and cmd:
                m = (
                    choose(game, args.white if game.board.white else args.black, rng)
                    if cmd == "bot"
                    else game.parse(entry)
                )
                game.play(m)
                print(game.history[-1][1])
            elif result:
                print("Game over. Type new, undo or quit.")
        except (ValueError, OSError, KeyError, TypeError) as exc:
            print(exc)


def main():
    parser = argparse.ArgumentParser(
        description="Play ordinary chess or simulate games offline."
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--terminal",
        action="store_true",
        help="use keyboard input instead of the browser",
    )
    modes.add_argument(
        "--board", action="store_true", help="open a local browser board"
    )
    parser.add_argument(
        "--opponent", choices=STYLES, help="play the terminal game against a computer"
    )
    parser.add_argument("--side", choices=("white", "black"), default="white")
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--show-moves", action="store_true", help="print numbered moves for each batch game")
    modes.add_argument("--simulate", type=int, metavar="GAMES")
    modes.add_argument(
        "--perft", type=int, metavar="DEPTH", help="count all legal continuations"
    )
    parser.add_argument("--fen", default=START)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--white", choices=STYLES, default="active")
    parser.add_argument("--black", choices=STYLES, default="material")
    parser.add_argument(
        "--limit", type=int, default=200, help="maximum simulated half-moves per game"
    )
    modes.add_argument(
        "--paired",
        type=int,
        metavar="PAIRS",
        help="compare computer styles with colors swapped",
    )
    modes.add_argument(
        "--divide",
        type=int,
        metavar="DEPTH",
        help="show move tree counts per first move",
    )
    modes.add_argument(
        "--audit",
        action="store_true",
        help="check consistency across play, simulation, notation and replay",
    )
    args = parser.parse_args()
    try:
        board = Board.read(args.fen)
    except ValueError as exc:
        parser.error(str(exc))
    if args.opponent and any(
        (
            args.board,
            args.audit,
            args.simulate is not None,
            args.perft is not None,
            args.paired is not None,
            args.divide is not None,
        )
    ):
        parser.error("--opponent selects interactive terminal play")
    if args.side == "black" and not args.opponent:
        parser.error("--side black needs --opponent")
    if args.port < 0 or args.port > 65535:
        parser.error("Choose a valid port")
    if args.limit < 1:
        parser.error("--limit must be positive")
    if args.audit:
        from .audit import main as audit

        audit()
        return
    if args.divide is not None:
        from .counts import count_report

        if not 1 <= args.divide <= 5:
            parser.error("Choose a divide depth of 1–5")
        count_report(board, args.divide)
        return
    if args.paired is not None:
        if args.paired < 1:
            parser.error("Choose at least one pair")
        trial = Series(board, Settings(args.white, args.black, args.limit))
        trial.simulate(
            args.seed if args.seed is not None else randbits(32), args.paired, True
        )
        print("\n".join(trial.lines()))
        return
    if args.board:
        from .desk import run_server

        run_server(args.port, board, args.seed, open_browser=sys.stdin.isatty())
    elif args.simulate is not None:
        if args.simulate < 1:
            parser.error("--simulate must be positive")
        batch(
            board,
            args.simulate,
            args.seed if args.seed is not None else randbits(32),
            args.white,
            args.black,
            args.limit,
            args.show_moves,
        )
    elif args.perft is not None:
        if not 0 <= args.perft <= 6:
            parser.error("Choose depth 0–6")
        print(perft(board, args.perft))
    elif sys.stdin.isatty() and sys.stdout.isatty() and not args.terminal and not args.opponent and os.environ.get("TERM","dumb")!="dumb":
        import curses
        from .terminal_board import launch
        try:
            launch(args)
        except curses.error:
            interactive(args)
    else:
        interactive(args)

