"""Mouse and keyboard chessboard inside the terminal."""
import curses
from random import Random

from .board import Board, label
from .game import Game
from .geometry import NAMES
from .analysis import Inventory
from .players import choose

LEFT, TOP, CELL = 3, 2, 4


def clicked(x, y):
    col = (x - LEFT) // CELL
    row = y - TOP
    if 0 <= col < 8 and 0 <= row < 8:
        return (7 - row) * 8 + col
    return None


class Table:
    def __init__(self, args):
        self.game = Game(Board.read(args.fen))
        self.rng = Random(args.seed)
        self.styles = (args.black, args.white)
        self.selected = None
        self.pending = []
        self.entry = ""
        self.notice = "Click a piece, then a destination. Or type e4 and press Enter."

    def play(self, move):
        self.game.play(move)
        self.notice = "Played " + self.game.history[-1][1]
        self.selected = None
        self.pending = []

    def select(self, spot):
        if self.game.result():
            return
        options = [m for m in self.game.moves if m.start == self.selected and m.end == spot]
        if len(options) == 1:
            self.play(options[0])
        elif options:
            self.pending = options
            self.notice = "Promote: press Q, R, B or N."
        else:
            piece = self.game.board.cells[spot]
            own = piece != "." and piece.isupper() == self.game.board.white
            self.selected = spot if own and spot != self.selected else None
            self.pending = []
            self.notice = "Select a highlighted destination." if self.selected is not None else "Select a piece to move."

    def command(self, command):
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
            from .cli import finish
            ending = finish(self.game, self.rng, self.styles[1], self.styles[0], 200)
            self.selected = None
            self.pending = []
            self.notice = ending.reason
        elif command == "moves":
            self.notice = " ".join(self.game.notation(m) for m in self.game.moves)
        elif command:
            self.play(self.game.parse(command))


def render(screen, table):
    screen.erase()
    h, w = screen.getmaxyx()
    def put(y, x, text, style=0):
        if y < h and x < w-1:
            screen.addnstr(y, x, text, w-x-1, style)
    if w < 37 or h < 18:
        put(0, 0, "Enlarge terminal to 37 x 18. Esc quits.")
        screen.refresh()
        return False
    game = table.game
    board = game.board
    end = game.result()
    side = "White" if board.white else "Black"
    put(0, 0, f"Chess Workshop   {end.reason if end else side+' to move'}" + (" • check" if not end and board.checked(board.white) else ""), curses.A_BOLD)
    targets = {m.end for m in game.moves if m.start == table.selected}
    for row in range(8):
        put(TOP+row, 0, str(8-row))
        for col in range(8):
            i = (7-row)*8+col
            p = board.cells[i]
            mark = "·" if p=="." else p
            text = f" {mark}  "
            if i == table.selected:
                text = f"[{mark}] "
            elif i in targets:
                text = f"({mark}) "
            style = curses.A_REVERSE if (col+row)%2 else curses.A_NORMAL
            put(TOP+row, LEFT+col*CELL, text, style)
    put(10, LEFT, " a   b   c   d   e   f   g   h")
    if table.selected is not None:
        spot = table.selected
        put(11, 0, f"{label(spot)} {NAMES[board.cells[spot].lower()]} • {len(targets)} legal destinations")
    else:
        last = game.history[-1][1] if game.history else "—"
        put(11, 0, f"Move {board.number} • Last: {last} • Material (White): {Inventory.count(board).balance/100:+g}")
    put(12, 0, "[ Bot ] [ Undo ] [ Simulate ] [ Quit ]")
    put(13, 0, "Uppercase: White   Lowercase: Black")
    put(14, 0, table.notice)
    put(16, 0, "Move or command: "+table.entry)
    screen.refresh()
    return True


def run(screen,args):
    table = Table(args)
    screen.keypad(True)
    curses.mouseinterval(0)
    curses.mousemask(curses.BUTTON1_PRESSED)
    while True:
        fits = render(screen,table)
        key = screen.getch()
        if key == 27:
            return
        if not fits:
            continue
        try:
            if key == curses.KEY_MOUSE:
                _,x,y,_,buttons = curses.getmouse()
                if not buttons & curses.BUTTON1_PRESSED:
                    continue
                spot = clicked(x,y)
                if spot is not None:
                    table.select(spot)
                elif y == 12:
                    for start,end,action in ((0,6,"bot"),(8,15,"undo"),(17,28,"auto"),(30,37,"quit")):
                        if start<=x<=end:
                            if action=="quit":
                                return
                            table.command(action)
            elif table.pending and 0<=key<128 and chr(key).lower() in "qrbn":
                table.play(next(m for m in table.pending if m.promotion==chr(key).lower()))
            elif key in (10,13,curses.KEY_ENTER):
                entry, table.entry = table.entry.strip(), ""
                if entry in ("quit","q"):
                    return
                table.command(entry)
            elif key in (8,127,curses.KEY_BACKSPACE):
                table.entry=table.entry[:-1]
            elif 32<=key<127:
                table.entry+=chr(key)
        except (ValueError,curses.error) as exc:
            table.notice=str(exc)


def launch(args):
    curses.wrapper(run,args)
