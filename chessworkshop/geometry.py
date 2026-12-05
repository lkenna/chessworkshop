"""Board geometry for overlays, inspection and the interactive move guide."""

from .board import DIAG, ORTHO, KNIGHT, step, label


def ray(board, origin, direction):
    x, y = direction
    spot = step(origin, x, y)
    while spot is not None:
        yield spot
        if board.cells[spot] != ".":
            break
        spot = step(spot, x, y)


def covered(board, origin):
    piece = board.cells[origin]
    if piece == ".":
        return set()
    kind = piece.lower()
    if kind == "p":
        dy = 1 if piece.isupper() else -1
        return {spot for dx in (-1, 1) if (spot := step(origin, dx, dy)) is not None}
    if kind in ("k", "n"):
        offsets = KNIGHT if kind == "n" else ORTHO + DIAG
        return {
            spot for dx, dy in offsets if (spot := step(origin, dx, dy)) is not None
        }
    directions = {"b": DIAG, "r": ORTHO, "q": ORTHO + DIAG}[kind]
    return {spot for direction in directions for spot in ray(board, origin, direction)}


def controllers(board):
    table = [[] for _ in range(64)]
    for origin, piece in enumerate(board.cells):
        if piece != ".":
            for target in covered(board, origin):
                table[target].append(origin)
    return table


def between(start, end):
    ax, ay = start % 8, start // 8
    bx, by = end % 8, end // 8
    dx, dy = bx - ax, by - ay
    if dx and dy and abs(dx) != abs(dy):
        return ()
    dx = (dx > 0) - (dx < 0)
    dy = (dy > 0) - (dy < 0)
    if not (dx or dy):
        return ()
    path = []
    spot = step(start, dx, dy)
    while spot is not None and spot != end:
        path.append(spot)
        spot = step(spot, dx, dy)
    return tuple(path)


def pins(board, white):
    king = board.cells.index("K" if white else "k")
    found = {}
    for dx, dy in ORTHO + DIAG:
        possible = None
        spot = step(king, dx, dy)
        while spot is not None:
            piece = board.cells[spot]
            if piece != ".":
                if piece.isupper() == white:
                    if possible is not None:
                        break
                    possible = spot
                else:
                    if possible is not None and piece.lower() in (
                        "bq" if dx and dy else "rq"
                    ):
                        found[possible] = spot
                    break
            spot = step(spot, dx, dy)
    return found


def attacks_on(board, target, white):
    return [
        i
        for i, p in enumerate(board.cells)
        if p != "." and p.isupper() == white and target in covered(board, i)
    ]


NAMES = {
    "p": "pawn",
    "n": "knight",
    "b": "bishop",
    "r": "rook",
    "q": "queen",
    "k": "king",
}


def describe_square(game, target):
    b = game.board
    piece = b.cells[target]
    name = (
        "empty"
        if piece == "."
        else ("White " if piece.isupper() else "Black ") + NAMES[piece.lower()]
    )
    report = [f"{label(target)}: {name}"]
    for side in (True, False):
        color = "White" if side else "Black"
        spots = attacks_on(b, target, side)
        report.append(
            color
            + " controls this square from: "
            + (", ".join(map(label, spots)) or "none")
        )
    if piece != ".":
        pinned = pins(b, piece.isupper())
        if target in pinned:
            report.append("Pinned to its king by " + label(pinned[target]))
        if piece.isupper() == b.white:
            choices = [game.notation(m) for m in game.moves if m.start == target]
            report.append("Legal moves: " + (", ".join(choices) or "none"))
    return report
