"""Small inspectable opponents. Scores are for choosing moves, not chess ratings."""

VALUES = {"P": 100, "N": 320, "B": 330, "R": 500, "Q": 900, "K": 0, ".": 0}
STYLES = ("random", "material", "active")


def score(board, move, style):
    piece = board.cells[move.start].upper()
    victim = board.cells[move.end].upper()
    if piece == "P" and move.start % 8 != move.end % 8 and victim == ".":
        victim = "P"
    value = VALUES[victim]
    if move.promotion:
        value += VALUES[move.promotion.upper()] - 100
    if style == "active":
        future = board.after(move)
        if future.attacked(move.end, future.white):
            value -= VALUES[future.cells[move.end].upper()] // 2
        if future.checked(future.white):
            value += 35
        if piece == "K" and abs(move.start - move.end) == 2:
            value += 60
        if piece in "NB" and move.start // 8 in (0, 7):
            value += 20
        x, y = move.end % 8, move.end // 8
        value += int(14 - abs(2 * x - 7) - abs(2 * y - 7))
        if piece == "P":
            value += 2 * (y if board.white else 7 - y)
    return value


def choose(game, style, rng):
    if style not in STYLES:
        raise ValueError("Unknown player")
    if style == "random":
        return rng.choice(game.moves)
    scored = [(score(game.board, m, style), m) for m in game.moves]
    best = max(v for v, m in scored)
    return rng.choice([m for v, m in scored if v == best])
