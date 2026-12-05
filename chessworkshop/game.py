"""Standard adjudication and notation. Subclass StandardRules for variant work."""

from collections import Counter
from dataclasses import dataclass

from .board import Board, FILES, label


class StandardRules:
    name = "standard"

    def moves(self, board):
        return list(board.legal())

    def apply(self, board, move):
        return board.after(move)

    def key(self, board, moves):
        ep = board.ep
        if ep is not None and not any(
            m.end == ep
            and board.cells[m.start].lower() == "p"
            and m.start % 8 != ep % 8
            for m in moves
        ):
            ep = None
        return board.cells, board.white, board.rights, ep

    def dead_material(self, board):
        men = [
            (i, p.lower())
            for i, p in enumerate(board.cells)
            if p.lower() not in (".", "k")
        ]
        if not men or len(men) == 1 and men[0][1] in "bn":
            return True
        if all(p == "b" for i, p in men):
            return len({(i % 8 + i // 8) % 2 for i, p in men}) == 1
        return False


@dataclass(frozen=True)
class Result:
    score: str
    reason: str


class Game:
    def __init__(self, board=None, rules=None):
        self.rules = rules or StandardRules()
        self.positions = [board or Board.read()]
        self.history = []
        self.keys = []
        self.counts = Counter()
        self.declared = None
        self.intended = None
        self.refresh()
        self.add_key()

    @property
    def board(self):
        return self.positions[-1]

    def refresh(self):
        self.moves = self.rules.moves(self.board)

    def add_key(self):
        key = self.rules.key(self.board, self.moves)
        self.keys.append(key)
        self.counts[key] += 1

    def claims(self):
        answers = []
        if self.counts[self.keys[-1]] >= 3:
            answers.append("threefold repetition")
        if self.board.quiet >= 100:
            answers.append("fifty-move rule")
        return answers

    def result(self):
        if self.declared:
            return self.declared
        if not self.moves:
            if self.board.checked(self.board.white):
                return Result("0-1" if self.board.white else "1-0", "checkmate")
            return Result("1/2-1/2", "stalemate")
        if self.rules.dead_material(self.board):
            return Result("1/2-1/2", "insufficient material")
        if self.board.quiet >= 150:
            return Result("1/2-1/2", "seventy-five-move rule")
        if self.counts[self.keys[-1]] >= 5:
            return Result("1/2-1/2", "fivefold repetition")
        return None

    def notation(self, move):
        b = self.board
        p = b.cells[move.start].upper()
        if p == "K" and abs(move.start - move.end) == 2:
            return "O-O" if move.end > move.start else "O-O-O"
        take = b.cells[move.end] != "." or p == "P" and move.start % 8 != move.end % 8
        prefix = "" if p == "P" else p
        if p == "P" and take:
            prefix = FILES[move.start % 8]
        if p != "P":
            alternatives = [
                m
                for m in self.moves
                if m != move and m.end == move.end and b.cells[m.start].upper() == p
            ]
            if alternatives:
                samefile = any(m.start % 8 == move.start % 8 for m in alternatives)
                samerank = any(m.start // 8 == move.start // 8 for m in alternatives)
                prefix += (
                    label(move.start)
                    if samefile and samerank
                    else (
                        str(move.start // 8 + 1) if samefile else FILES[move.start % 8]
                    )
                )
        return (
            prefix
            + ("x" if take else "")
            + label(move.end)
            + ("=" + move.promotion.upper() if move.promotion else "")
        )

    def parse(self, text):
        text = text.strip().replace("0", "O").rstrip("+#")
        for move in self.moves:
            if str(move) == text.lower() or self.notation(move) == text:
                return move
        raise ValueError("Illegal or ambiguous move. Type moves to see legal choices.")

    def play(self, move):
        if self.result() or move not in self.moves:
            raise ValueError("Move unavailable")
        name = self.notation(move)
        self.positions.append(self.rules.apply(self.board, move))
        self.refresh()
        if self.board.checked(self.board.white):
            name += "+" if self.moves else "#"
        self.history.append((move, name))
        self.add_key()

    def undo(self):
        if not self.history:
            raise ValueError("Already at the starting position")
        self.declared = None
        self.intended = None
        key = self.keys.pop()
        self.counts[key] -= 1
        if self.counts[key] == 0:
            del self.counts[key]
        self.positions.pop()
        self.history.pop()
        self.refresh()

    def fork(self):
        """Copy game containers while sharing immutable positions and moves."""
        copy = Game.__new__(Game)
        copy.rules = self.rules
        copy.positions = self.positions.copy()
        copy.history = self.history.copy()
        copy.keys = self.keys.copy()
        copy.counts = self.counts.copy()
        copy.moves = self.moves.copy()
        copy.declared = self.declared
        copy.intended = self.intended
        return copy

    def prospective_claims(self, move):
        if self.result() or move not in self.moves:
            return []
        future = self.rules.apply(self.board, move)
        key = self.rules.key(future, self.rules.moves(future))
        claims = []
        if self.counts[key] + 1 >= 3:
            claims.append("threefold repetition")
        if future.quiet >= 100:
            claims.append("fifty-move rule")
        return claims

    def claim(self, intended=None):
        claims = (
            self.claims() if intended is None else self.prospective_claims(intended)
        )
        if self.result() or not claims:
            raise ValueError("No draw can be claimed in this position")
        self.intended = intended
        self.declared = Result("1/2-1/2", claims[0])
