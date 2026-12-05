"""Local archive of games the user chooses to keep; no supplied match records."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import sqlite3

from .notation import Record, read, write


@dataclass(frozen=True)
class Listing:
    id: int
    title: str
    white: str
    black: str
    score: str
    plies: int


@dataclass(frozen=True)
class Continuation:
    move: str
    san: str
    occurrences: int
    white_wins: int
    black_wins: int
    draws: int
    unfinished: int


def signature(board):
    # FEN counters are irrelevant to a position lookup. Normalize unused
    # en-passant targets so identical legal positions join in the explorer.
    placement, turn, rights, ep, *_ = board.fen().split()
    if board.ep is not None:
        usable = any(
            m.end == board.ep
            and m.start % 8 != m.end % 8
            and board.cells[m.start].lower() == "p"
            for m in board.legal()
        )
        if not usable:
            ep = "-"
    return " ".join((placement, turn, rights, ep))


class Library:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS games(
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            white TEXT NOT NULL,
            black TEXT NOT NULL,
            score TEXT NOT NULL,
            plies INTEGER NOT NULL,
            notation TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS positions(
            game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
            ply INTEGER NOT NULL,
            position TEXT NOT NULL,
            move TEXT NOT NULL,
            san TEXT NOT NULL,
            PRIMARY KEY(game_id,ply)
        );
        CREATE INDEX IF NOT EXISTS positions_lookup ON positions(position);
        CREATE TABLE IF NOT EXISTS notes(
            game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
            ply INTEGER NOT NULL,
            text TEXT NOT NULL,
            PRIMARY KEY(game_id,ply)
        );
        """)

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def keep(self, title, record):
        title = title.strip()
        if not title:
            raise ValueError("Give the game a title")
        game = record.game
        text = write(game, record.tags, record.score)
        white = record.tags.get("White", "White")
        black = record.tags.get("Black", "Black")
        with self.db:
            row = self.db.execute(
                "INSERT INTO games(title,white,black,score,plies,notation) VALUES(?,?,?,?,?,?)",
                (title, white, black, record.score, len(game.history), text),
            )
            game_id = row.lastrowid
            for i, (move, san) in enumerate(game.history):
                self.db.execute(
                    "INSERT INTO positions VALUES(?,?,?,?,?)",
                    (game_id, i, signature(game.positions[i]), str(move), san),
                )
        return game_id

    def store_game(self, title, game):
        result = game.result()
        record = Record({}, game, result.score if result else "*")
        return self.keep(title, record)

    def load(self, game_id):
        row = self.db.execute(
            "SELECT notation FROM games WHERE id=?", (game_id,)
        ).fetchone()
        if not row:
            raise ValueError("Unknown game number")
        return read(row[0])

    def games(self, query="", score=None):
        filters = []
        args = []
        if query:
            filters.append(
                "(instr(lower(title),lower(?)) OR instr(lower(white),lower(?)) OR instr(lower(black),lower(?)))"
            )
            args.extend([query] * 3)
        if score is not None:
            filters.append("score=?")
            args.append(score)
        sql = "SELECT id,title,white,black,score,plies FROM games"
        if filters:
            sql += " WHERE " + " AND ".join(filters)
        rows = self.db.execute(sql + " ORDER BY id DESC", args)
        return [Listing(*row) for row in rows]

    def note(self, game_id, ply, text):
        row = self.db.execute(
            "SELECT plies FROM games WHERE id=?", (game_id,)
        ).fetchone()
        if not row or not 0 <= ply <= row[0]:
            raise ValueError("Choose a position in an archived game")
        with self.db:
            self.db.execute(
                "INSERT INTO notes VALUES(?,?,?) ON CONFLICT(game_id,ply) "
                "DO UPDATE SET text=excluded.text",
                (game_id, ply, text),
            )

    def notes(self, game_id):
        rows = self.db.execute(
            "SELECT ply,text FROM notes WHERE game_id=? ORDER BY ply", (game_id,)
        )
        return dict(rows)

    def lookup(self, board):
        return list(
            self.db.execute(
                "SELECT game_id,ply FROM positions WHERE position=? ORDER BY game_id,ply",
                (signature(board),),
            )
        )

    def continuations(self, board):
        rows = self.db.execute(
            """
            SELECT p.move,p.san,g.score,COUNT(*)
            FROM positions p JOIN games g ON g.id=p.game_id
            WHERE position=? GROUP BY p.move,p.san,g.score
            """,
            (signature(board),),
        )
        moves = {}
        for move, san, score, n in rows:
            if (move, san) not in moves:
                moves[move, san] = Counter()
            moves[move, san][score] += n
        entries = []
        for (move, san), counts in moves.items():
            entries.append(
                Continuation(
                    move,
                    san,
                    sum(counts.values()),
                    counts["1-0"],
                    counts["0-1"],
                    counts["1/2-1/2"],
                    counts["*"],
                )
            )
        return sorted(entries, key=lambda entry: (-entry.occurrences, entry.move))


def menu(library, game):
    from .review import run

    print(
        "Archive: keep TITLE, list, find TEXT, open ID, next, note ID PLY TEXT, notes ID, exit"
    )
    while True:
        try:
            entry = input("archive> ").strip()
        except EOFError:
            return
        cmd, _, text = entry.partition(" ")
        try:
            if cmd in ("exit", "q"):
                return
            if cmd == "keep":
                print("Archived game", library.store_game(text, game))
            elif cmd in ("list", "find"):
                for g in library.games(text):
                    print(
                        f"{g.id}: {g.title} • {g.white} / {g.black} • {g.score} • {g.plies} half-moves"
                    )
            elif cmd == "open":
                run(library.load(int(text)).game)
            elif cmd == "next":
                rows = library.continuations(game.board)
                for r in rows:
                    print(
                        f"{r.san}: {r.occurrences} appearances, {r.white_wins} White wins, "
                        f"{r.black_wins} Black wins, {r.draws} draws, {r.unfinished} unfinished"
                    )
                if not rows:
                    print("No archived continuation from this position")
            elif cmd == "note":
                game_id, ply, note = text.split(" ", 2)
                library.note(int(game_id), int(ply), note)
            elif cmd == "notes":
                for ply, note in library.notes(int(text)).items():
                    print(f"Half-move {ply}: {note}")
            else:
                print("Unknown archive command")
        except (ValueError, OSError) as exc:
            print(exc)
