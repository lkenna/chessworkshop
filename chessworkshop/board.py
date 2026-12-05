"""Original chess move generation. Squares run from a1=0 to h8=63."""

from dataclasses import dataclass

FILES = "abcdefgh"
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))
KNIGHT = ((2, 1), (1, 2), (-2, 1), (-1, 2), (2, -1), (1, -2), (-2, -1), (-1, -2))


def square(name):
    if len(name) != 2 or name[0] not in FILES or name[1] not in "12345678":
        raise ValueError("Expected a square such as e4")
    return FILES.index(name[0]) + 8 * (int(name[1]) - 1)


def label(index):
    return FILES[index % 8] + str(index // 8 + 1)


def step(origin, dx, dy):
    x, y = origin % 8 + dx, origin // 8 + dy
    if 0 <= x < 8 and 0 <= y < 8:
        return 8 * y + x
    return None


@dataclass(frozen=True)
class Move:
    start: int
    end: int
    promotion: str = ""

    def __str__(self):
        return label(self.start) + label(self.end) + self.promotion


@dataclass(frozen=True)
class Board:
    cells: tuple
    white: bool
    rights: str
    ep: int | None
    quiet: int
    number: int

    @classmethod
    def read(cls, fen=START):
        parts = fen.split()
        if len(parts) != 6:
            raise ValueError("FEN needs six fields")
        ranks, turn, rights, ep, quiet, number = parts
        cells = []
        rows = ranks.split("/")
        if len(rows) != 8:
            raise ValueError("Expected eight ranks")
        for row in reversed(rows):
            line = []
            for char in row:
                if char in "12345678":
                    line.extend("." * int(char))
                elif char in "prnbqkPRNBQK":
                    line.append(char)
                else:
                    raise ValueError("Unknown piece")
            if len(line) != 8:
                raise ValueError("Rank length must be eight")
            cells.extend(line)
        if cells.count("K") != 1 or cells.count("k") != 1:
            raise ValueError("Expected one king per side")
        if turn not in ("w", "b") or (
            rights != "-" and any(c not in "KQkq" for c in rights)
        ):
            raise ValueError("Invalid turn or castling rights")
        if int(quiet) < 0 or int(number) < 1:
            raise ValueError("Invalid move counters")
        target = None if ep == "-" else square(ep)
        if target is not None and (
            target // 8 != (5 if turn == "w" else 2) or cells[target] != "."
        ):
            raise ValueError("Invalid en passant target")
        return cls(
            tuple(cells),
            turn == "w",
            "".join(c for c in "KQkq" if c in rights),
            target,
            int(quiet),
            int(number),
        )

    def fen(self):
        rows = []
        for rank in range(7, -1, -1):
            row = ""
            blanks = 0
            for piece in self.cells[rank * 8 : rank * 8 + 8]:
                if piece == ".":
                    blanks += 1
                else:
                    if blanks:
                        row += str(blanks)
                    blanks = 0
                    row += piece
            if blanks:
                row += str(blanks)
            rows.append(row)
        return " ".join(
            (
                "/".join(rows),
                "w" if self.white else "b",
                self.rights or "-",
                label(self.ep) if self.ep is not None else "-",
                str(self.quiet),
                str(self.number),
            )
        )

    def attacked(self, target, by_white):
        def attacker(p, kinds):
            return p is not None and self.cells[p] in (
                kinds.upper() if by_white else kinds
            )

        for dx in (-1, 1):
            if attacker(step(target, dx, -1 if by_white else 1), "p"):
                return True
        for dx, dy in KNIGHT:
            if attacker(step(target, dx, dy), "n"):
                return True
        for dx, dy in ORTHO + DIAG:
            p = step(target, dx, dy)
            if attacker(p, "k"):
                return True
            while p is not None:
                if self.cells[p] != ".":
                    if attacker(p, "bq" if dx and dy else "rq"):
                        return True
                    break
                p = step(p, dx, dy)
        return False

    def checked(self, white):
        return self.attacked(self.cells.index("K" if white else "k"), not white)

    def pawn(self, start):
        forward = 1 if self.white else -1

        def advance(end):
            if end // 8 in (0, 7):
                for piece in "qrbn":
                    yield Move(start, end, piece)
            else:
                yield Move(start, end)

        end = step(start, 0, forward)
        if end is not None and self.cells[end] == ".":
            yield from advance(end)
            if start // 8 == (1 if self.white else 6):
                double = step(end, 0, forward)
                if self.cells[double] == ".":
                    yield Move(start, double)
        for dx in (-1, 1):
            end = step(start, dx, forward)
            if end is None:
                continue
            piece = self.cells[end]
            capture = (
                piece != "." and piece.isupper() != self.white and piece.lower() != "k"
            )
            passing = end == self.ep and self.cells[end - 8 * forward] == (
                "p" if self.white else "P"
            )
            if capture or passing:
                yield from advance(end)

    def castles(self, start):
        home = 4 if self.white else 60
        if start != home or self.checked(self.white):
            return
        rook = "R" if self.white else "r"
        for right, direction, corner in (("K", 1, home + 3), ("Q", -1, home - 4)):
            if (
                right if self.white else right.lower()
            ) not in self.rights or self.cells[corner] != rook:
                continue
            if any(
                self.cells[p] != "." for p in range(home + direction, corner, direction)
            ):
                continue
            if not self.attacked(home + direction, not self.white):
                yield Move(home, home + 2 * direction)

    def candidates(self):
        for start, piece in enumerate(self.cells):
            if piece == "." or piece.isupper() != self.white:
                continue
            kind = piece.lower()
            if kind == "p":
                yield from self.pawn(start)
                continue
            directions = {
                "n": KNIGHT,
                "b": DIAG,
                "r": ORTHO,
                "q": ORTHO + DIAG,
                "k": ORTHO + DIAG,
            }[kind]
            for dx, dy in directions:
                end = step(start, dx, dy)
                while end is not None:
                    other = self.cells[end]
                    if other == "." or (
                        other.isupper() != self.white and other.lower() != "k"
                    ):
                        yield Move(start, end)
                    if other != "." or kind in "nk":
                        break
                    end = step(end, dx, dy)
            if kind == "k":
                yield from self.castles(start)

    def after(self, move):
        """Apply a generated candidate; public game entry validates legality."""
        a, b = move.start, move.end
        cells = list(self.cells)
        piece = cells[a]
        capture = cells[b] != "."
        rights = self.rights
        if piece.lower() == "p" and b == self.ep and a % 8 != b % 8:
            cells[b + (-8 if self.white else 8)] = "."
            capture = True
        if piece.lower() == "k":
            for right in ("KQ" if self.white else "kq"):
                rights = rights.replace(right, "")
            if abs(a - b) == 2:
                corner = a + 3 if b > a else a - 4
                cells[(a + b) // 2], cells[corner] = cells[corner], "."
        for corner, right in ((0, "Q"), (7, "K"), (56, "q"), (63, "k")):
            if corner in (a, b):
                rights = rights.replace(right, "")
        cells[a] = "."
        cells[b] = (
            (move.promotion.upper() if self.white else move.promotion)
            if move.promotion
            else piece
        )
        ep = (a + b) // 2 if piece.lower() == "p" and abs(a - b) == 16 else None
        return Board(
            tuple(cells),
            not self.white,
            rights,
            ep,
            0 if capture or piece.lower() == "p" else self.quiet + 1,
            self.number + int(not self.white),
        )

    def legal(self):
        for move in self.candidates():
            if not self.after(move).checked(self.white):
                yield move
