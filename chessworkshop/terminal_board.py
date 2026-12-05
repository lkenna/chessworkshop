"""Mouse and keyboard chessboard inside the terminal."""

import curses
from time import monotonic
from random import Random
from dataclasses import dataclass

from .board import Board, label
from .game import Game
from .geometry import NAMES
from .analysis import Inventory
from .players import choose

GLYPHS = dict(zip("KQRBNPkqrbnp", "♔♕♖♗♘♙♚♛♜♝♞♟"))


@dataclass(frozen=True)
class Layout:
    height: int
    width: int

    @property
    def sidebar(self):
        return self.width >= 76

    @property
    def cell(self):
        return min(9, (self.width - (26 if self.sidebar else 5)) // 8)

    @property
    def rows(self):
        return max(1, min(3, (self.height - 7) // 8))

    @property
    def bottom(self):
        return 2 + 8 * self.rows

    def hit(self, x, y):
        col = (x - 3) // self.cell
        row = (y - 2) // self.rows
        if 0 <= col < 8 and 0 <= row < 8:
            return (7 - row) * 8 + col
        return None

    def buttons(self, promotion=False, playback=None):
        if promotion:
            choices = [("Queen", "q"), ("Rook", "r"), ("Bishop", "b"), ("Knight", "n")]
        elif playback:
            toggle = ("Pause", "pause") if playback == "running" else ("Resume", "resume")
            choices = [toggle, ("Step", "step"), ("Finish", "finish"), ("Exit", "stop")]
        elif self.width >= 52:
            choices = [
                ("Computer move", "bot"),
                ("Undo", "undo"),
                ("Simulate game", "auto"),
                ("Quit", "quit"),
            ]
        else:
            choices = [
                ("Bot", "bot"),
                ("Undo", "undo"),
                ("Simulate", "auto"),
                ("Quit", "quit"),
            ]
        x = 1
        for title, action in choices:
            text = "[" + title + "]"
            yield x, text, action
            x += len(text) + 1


class Table:
    def __init__(self, args):
        self.game = Game(Board.read(args.fen))
        self.rng = Random(args.seed)
        self.styles = (args.black, args.white)
        self.selected = None
        self.pending = []
        self.playback = None
        self.remaining = 0
        self.limit = getattr(args, "limit", 200)
        self.entry = ""
        self.notice = "Click a White piece to see its legal moves."

    def play(self, move):
        self.game.play(move)
        self.notice = "Played " + self.game.history[-1][1]
        self.selected = None
        self.pending = []

    def select(self, spot):
        if self.playback or self.game.result():
            return
        options = [
            m for m in self.game.moves if m.start == self.selected and m.end == spot
        ]
        if len(options) == 1:
            self.play(options[0])
        elif options:
            self.pending = options
            self.notice = "Choose a promotion piece below the board."
        else:
            piece = self.game.board.cells[spot]
            own = piece != "." and piece.isupper() == self.game.board.white
            self.selected = spot if own and spot != self.selected else None
            self.pending = []
            self.notice = (
                "Select a highlighted destination."
                if self.selected is not None
                else "Select a piece to move."
            )

    def command(self, command):
        if self.playback:
            if command == "stop":
                self.playback = None
            elif command == "finish":
                while self.playback:
                    self.advance()
            elif command == "step":
                self.playback = "paused"
                self.advance()
            elif command in ("pause", "resume"):
                self.playback = "paused" if command == "pause" else "running"
            return
        if command == "undo":
            self.game.undo()
            self.selected = None
            self.pending = []
            self.notice = "Move taken back."
        elif command == "bot":
            if self.game.result():
                raise ValueError("Game over.")
            self.play(choose(self.game, self.styles[self.game.board.white], self.rng))
        elif command == "auto":
            self.selected = None
            self.pending = []
            self.playback = "running"
            self.remaining = self.limit
            self.advance()
        elif command == "moves":
            self.notice = " ".join(self.game.notation(m) for m in self.game.moves)
        elif command:
            self.play(self.game.parse(command))

    def advance(self):
        game = self.game
        if self.remaining > 0 and not game.result():
            if game.claims():
                game.claim()
            else:
                before = game.board
                move = choose(game, self.styles[before.white], self.rng)
                self.play(move)
                self.remaining -= 1
                side = "White" if before.white else "Black"
                piece = NAMES[before.cells[move.start].lower()]
                self.notice = f"{side} {piece} {label(move.start)} → {label(move.end)} ({game.history[-1][1]})"
        ending = game.result()
        if ending or self.remaining <= 0:
            self.playback = None
            reason = ending.reason if ending else "simulation limit"
            self.notice = f"{self.notice} · {reason}"
        self.next_move = monotonic() + 0.8


def palette():
    if not curses.has_colors() or curses.COLORS < 256 or curses.COLOR_PAIRS < 16:
        return {}
    styles = {}
    for i, (name, bg) in enumerate(
        (
            ("light", 187),
            ("dark", 102),
            ("selected", 179),
            ("target", 108),
            ("last", 144),
            ("check", 174),
        )
    ):
        for j, white in enumerate((False, True)):
            pair = 1 + 2 * i + j
            curses.init_pair(pair, 231 if white else 16, bg)
            styles[name, white] = curses.color_pair(pair)
    return styles


def render(screen, table, styles):
    screen.erase()
    h, w = screen.getmaxyx()
    layout = Layout(h, w)

    def put(y, x, text, style=0):
        if 0 <= y < h and 0 <= x < w - 1:
            screen.addnstr(y, x, text, w - x - 1, style)

    if w < 37 or h < 17:
        put(0, 0, "Enlarge terminal to 37 x 17. Esc quits.")
        screen.refresh()
        return None
    g = table.game
    b = g.board
    side = "White" if b.white else "Black"
    ending = g.result()
    checked = b.checked(b.white)
    status = (
        (ending.reason + " " + ending.score)
        if ending
        else side + " to move" + (" • CHECK" if checked else "")
    )
    put(0, 1, "CHESS WORKSHOP", curses.A_BOLD)
    put(0, 18, status, curses.A_BOLD)
    targets = {m.end for m in g.moves if m.start == table.selected}
    last = g.history[-1][0] if g.history else None
    for row in range(8):
        y = 2 + row * layout.rows
        put(y, 1, str(8 - row))
        for col in range(8):
            x = 3 + col * layout.cell
            i = (7 - row) * 8 + col
            p = b.cells[i]
            key = "dark" if (row + col) % 2 else "light"
            if last and i in (last.start, last.end):
                key = "last"
            if i in targets:
                key = "target"
            if checked and p == ("K" if b.white else "k"):
                key = "check"
            if i == table.selected:
                key = "selected"
            style = styles.get(
                (key, p.isupper()),
                curses.A_REVERSE if (row + col) % 2 else curses.A_NORMAL,
            )
            icon = GLYPHS.get(p, " ")
            if i == table.selected:
                icon = "[" + icon + "]"
            elif i in targets:
                icon = "(" + icon + ")" if p != "." else "•"
            elif key == "check":
                icon = "!" + icon + "!"
            for offset in range(layout.rows):
                content = ""
                if offset == 0:
                    content = icon
                elif offset == 1 and p != "." and layout.cell >= 6:
                    content = NAMES[p.lower()].title()
                put(
                    y + offset,
                    x,
                    content.center(layout.cell),
                    style | (curses.A_BOLD if offset == 0 else 0),
                )
    for col, letter in enumerate("abcdefgh"):
        put(layout.bottom, 3 + col * layout.cell, letter.center(layout.cell))
    inventory = Inventory.count(b).balance
    balance = (
        "Even material"
        if not inventory
        else f"{'White' if inventory>0 else 'Black'} +{abs(inventory)/100:g} material"
    )
    if layout.sidebar:
        x = 5 + 8 * layout.cell
        put(2, x, "POSITION", curses.A_BOLD)
        put(3, x, f"Move {b.number}  ·  {balance}")
        put(5, x, "SELECTED PIECE", curses.A_BOLD)
        if table.playback:
            put(5, x, "SIMULATION    ", curses.A_BOLD)
            put(6, x, table.playback.capitalize())
        elif table.selected is None:
            put(6, x, "Click a " + side.lower() + " piece")
        else:
            p = b.cells[table.selected]
            put(6, x, f"{label(table.selected)}  {side} {NAMES[p.lower()]}")
            labels = sorted(label(spot) for spot in targets)
            put(7, x, "Legal destinations:")
            for n in range(0, len(labels), 6):
                put(8 + n // 6, x, " ".join(labels[n : n + 6]))
            if not labels:
                put(8, x, "None")
        if h >= 21:
            put(13, x, "RECENT MOVES", curses.A_BOLD)
            for i in range(max(0, len(g.history) - 4), len(g.history)):
                before = g.positions[i]
                put(
                    14 + i - max(0, len(g.history) - 4),
                    x,
                    f"{before.number}{'.' if before.white else '...'} {g.history[i][1]}",
                )
            if not g.history:
                put(14, x, "Opening position")
    for x, text, _ in layout.buttons(bool(table.pending), table.playback):
        put(layout.bottom + 1, x, text, curses.A_BOLD)
    put(layout.bottom + 2, 1, table.notice)
    put(layout.bottom + 3, 1, "Move: " + table.entry)
    screen.refresh()
    return layout


def run(screen, args):
    table = Table(args)
    screen.keypad(True)
    curses.mouseinterval(0)
    curses.mousemask(curses.BUTTON1_PRESSED)
    styles = palette()
    while True:
        fits = render(screen, table, styles)
        running = fits and table.playback == "running"
        delay = table.next_move - monotonic() if running else None
        if delay is not None and delay <= 0:
            table.advance()
            continue
        screen.timeout(max(1, int(delay * 1000)) if running else -1)
        key = screen.getch()
        if key == 27:
            return
        if not fits:
            continue
        try:
            if key == curses.KEY_MOUSE:
                _, x, y, _, buttons = curses.getmouse()
                if not buttons & curses.BUTTON1_PRESSED:
                    continue
                spot = fits.hit(x, y)
                if spot is not None:
                    table.select(spot)
                elif y == fits.bottom + 1:
                    for start, text, action in fits.buttons(bool(table.pending), table.playback):
                        if start <= x < start + len(text):
                            if table.pending:
                                table.play(
                                    next(
                                        m
                                        for m in table.pending
                                        if m.promotion == action
                                    )
                                )
                                break
                            if action == "quit":
                                return
                            table.command(action)
            elif table.pending and 0 <= key < 128 and chr(key).lower() in "qrbn":
                table.play(
                    next(m for m in table.pending if m.promotion == chr(key).lower())
                )
            elif key in (10, 13, curses.KEY_ENTER):
                entry, table.entry = table.entry.strip(), ""
                if entry in ("quit", "q"):
                    return
                table.command(entry)
            elif key in (8, 127, curses.KEY_BACKSPACE):
                table.entry = table.entry[:-1]
            elif 32 <= key < 127:
                table.entry += chr(key)
        except (ValueError, curses.error) as exc:
            table.notice = str(exc)


def launch(args):
    curses.wrapper(run, args)
