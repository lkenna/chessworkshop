"""Editable position draft. Validation happens before replacing the live game."""

from dataclasses import dataclass

from .board import Board, label, square


def color_name(white):
    return "White" if white else "Black"


@dataclass(frozen=True)
class Problem:
    field: str
    description: str

    def __str__(self):
        return self.field + ": " + self.description


class Draft:
    def __init__(self, board):
        self.cells = list(board.cells)
        self.white = board.white
        self.rights = board.rights
        self.ep = board.ep
        self.quiet = board.quiet
        self.number = board.number

    def put(self, piece, name):
        if len(piece) != 1 or piece not in "PRNBQKprnbqk.":
            raise ValueError(
                "Use P N B R Q K for White, lowercase for Black, or . to erase"
            )
        self.cells[square(name)] = piece

    def move(self, start, end):
        a, b = square(start), square(end)
        if self.cells[a] == ".":
            raise ValueError("The origin square is empty")
        if a != b:
            self.cells[b] = self.cells[a]
            self.cells[a] = "."

    def castling(self, rights):
        if rights == "-":
            rights = ""
        if any(c not in "KQkq" for c in rights):
            raise ValueError("Use KQkq or -")
        self.rights = "".join(c for c in "KQkq" if c in rights)

    def passing(self, target):
        self.ep = None if target == "-" else square(target)

    def counters(self, quiet, number):
        q, n = int(quiet), int(number)
        if q < 0 or n < 1:
            raise ValueError(
                "Half-moves must be nonnegative and move number must be positive"
            )
        self.quiet = q
        self.number = n

    def board(self):
        return Board(
            tuple(self.cells), self.white, self.rights, self.ep, self.quiet, self.number
        )

    def problems(self):
        out = []
        for white in (True, False):
            name = color_name(white)
            king = "K" if white else "k"
            pawn = "P" if white else "p"
            if self.cells.count(king) != 1:
                out.append(Problem("Kings", f"Expected one {name} king"))
            if self.cells.count(pawn) > 8:
                out.append(Problem("Pawns", f"Too many {name} pawns"))
            count = sum(p != "." and p.isupper() == white for p in self.cells)
            if count > 16:
                out.append(Problem("Pieces", f"Too many {name} pieces"))
        for i in (*range(8), *range(56, 64)):
            if self.cells[i].lower() == "p":
                out.append(Problem("Pawns", "Unpromoted pawn on " + label(i)))
        homes = {
            "K": ((4, "K"), (7, "R")),
            "Q": ((4, "K"), (0, "R")),
            "k": ((60, "k"), (63, "r")),
            "q": ((60, "k"), (56, "r")),
        }
        for right in self.rights:
            if any(self.cells[i] != expected for i, expected in homes[right]):
                out.append(
                    Problem(
                        "Castling",
                        f"{right} requires the original king and rook squares",
                    )
                )
        if self.ep is not None:
            advance = 8 if self.white else -8
            if self.ep // 8 != (5 if self.white else 2):
                out.append(
                    Problem("En passant", "Target rank disagrees with side to move")
                )
            elif self.cells[self.ep] != "." or self.cells[self.ep - advance] != (
                "p" if self.white else "P"
            ):
                out.append(
                    Problem(
                        "En passant",
                        "Target must be empty and behind a double-moved pawn",
                    )
                )
            elif self.cells[self.ep + advance] != "." or self.quiet != 0:
                out.append(
                    Problem(
                        "En passant",
                        "Pawn origin must be empty and the half-move clock zero",
                    )
                )
        if self.cells.count("K") == self.cells.count("k") == 1:
            b = self.board()
            if b.checked(not b.white):
                out.append(
                    Problem("Check", "The side which just moved left its king in check")
                )
        return out

    def finish(self):
        issues = self.problems()
        if issues:
            raise ValueError("; ".join(str(p) for p in issues))
        return self.board()


EDITOR_HELP = """put K e1         place a piece      erase e1         clear a square
move e2 e4       relocate a piece   turn white       choose side to move
castle KQkq      set rights         ep -             clear en passant target
counters 0 1     set move counters  empty            clear pieces and rights
check            explain problems   fen              show draft FEN
play             accept position    exit             discard draft"""


def edit(board):

    draft = Draft(board)
    print(EDITOR_HELP)
    while True:
        # Drafts may lack kings, so do not invoke the live-position renderer.
        cells = draft.cells
        for y in range(7, -1, -1):
            print(y + 1, " ".join(cells[y * 8 : y * 8 + 8]))
        print("  a b c d e f g h")
        try:
            tokens = input("position> ").split()
        except EOFError:
            return None
        if not tokens:
            continue
        cmd = tokens[0].lower()
        args = tokens[1:]
        try:
            if cmd in ("exit", "q"):
                return None
            if cmd == "play":
                return draft.finish()
            if cmd == "put" and len(args) == 2:
                draft.put(*args)
            elif cmd == "erase" and len(args) == 1:
                draft.put(".", args[0])
            elif cmd == "move" and len(args) == 2:
                draft.move(*args)
            elif cmd == "turn" and args in (["white"], ["black"]):
                draft.white = args[0] == "white"
            elif cmd == "castle" and len(args) == 1:
                draft.castling(args[0])
            elif cmd == "ep" and len(args) == 1:
                draft.passing(args[0])
            elif cmd == "counters" and len(args) == 2:
                draft.counters(*args)
            elif cmd == "empty":
                draft.cells = ["."] * 64
                draft.rights = ""
                draft.ep = None
                draft.quiet = 0
                draft.number = 1
            elif cmd == "check":
                issues = draft.problems()
                print("\n".join(map(str, issues)) or "Ready to play")
            elif cmd == "fen":
                print(draft.board().fen())
            else:
                print(EDITOR_HELP)
        except ValueError as exc:
            print(exc)
