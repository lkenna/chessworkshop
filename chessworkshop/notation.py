"""Read and write single-game PGN main lines.

Parenthesized analysis is skipped during import. Comments stay out of move
parsing, including comments which span multiple lines or contain variations.
"""

from dataclasses import dataclass
import re

from .board import Board, START
from .game import Game

RESULTS = {"1-0", "0-1", "1/2-1/2", "*"}
TAG = re.compile(r'^\[([A-Za-z][A-Za-z0-9_]*)\s+"((?:[^"\\]|\\.)*)"\s*\]\s*$')
NUMBER = re.compile(r"^\d+\.(?:\.\.)?")
NAG = re.compile(r"\$[0-9]+")


class NotationError(ValueError):
    pass


@dataclass
class Record:
    tags: dict
    game: Game
    score: str


def unescape(text):
    result = []
    escaped = False
    for char in text:
        if escaped:
            result.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        else:
            result.append(char)
    if escaped:
        raise NotationError("Unterminated tag escape")
    return "".join(result)


def escape(text):
    if "\n" in text or "\r" in text:
        raise NotationError("Tags must fit on one line")
    return text.replace("\\", "\\\\").replace('"', '\\"')


def split_headers(text):
    tags = {}
    lines = text.lstrip("\ufeff").splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue
        if not line.startswith("["):
            break
        match = TAG.fullmatch(line)
        if not match:
            raise NotationError(f"Malformed tag at line {index + 1}")
        key, value = match.groups()
        if key in tags:
            raise NotationError(f"Repeated tag {key}")
        tags[key] = unescape(value)
        index += 1
    return tags, "\n".join(lines[index:])


def tokens(text):
    word = []
    variation = 0
    brace = False
    line_comment = False
    for char in text:
        if line_comment:
            if char == "\n":
                line_comment = False
            continue
        if brace:
            if char == "}":
                brace = False
            continue
        if char.isspace() or char in "{}();":
            if word:
                yield "".join(word)
                word.clear()
            if char == "{":
                brace = True
            elif char == "}":
                raise NotationError("Unexpected closing comment")
            elif char == ";":
                line_comment = True
            elif char == "(":
                variation += 1
            elif char == ")":
                variation -= 1
                if variation < 0:
                    raise NotationError("Unexpected closing variation")
            continue
        if not variation:
            word.append(char)
    if brace or variation:
        raise NotationError("Unterminated comment or variation")
    if word:
        yield "".join(word)


def read(text):
    tags, movetext = split_headers(text)
    try:
        initial = Board.read(tags.get("FEN", START))
    except ValueError as exc:
        raise NotationError(f"Invalid starting position: {exc}") from exc
    game = Game(initial)
    result = None
    for token in tokens(movetext):
        token = NAG.sub("", NUMBER.sub("", token))
        if not token or token in ("...", "e.p."):
            continue
        if result is not None:
            raise NotationError(
                "Unexpected text after result; import one game at a time"
            )
        if token in RESULTS:
            result = token
            continue
        try:
            move = game.parse(token.rstrip("!?"))
            game.play(move)
        except ValueError as exc:
            raise NotationError(
                f"At move {game.board.number}, could not play {token!r}"
            ) from exc
    score = result or tags.get("Result", "*")
    if score not in RESULTS:
        raise NotationError("Unknown result")
    if result and "Result" in tags and result != tags["Result"]:
        raise NotationError("Header and movetext scores disagree")
    observed = game.result()
    if observed and score not in ("*", observed.score):
        raise NotationError("Recorded score contradicts the final board")
    return Record(tags, game, score)


def moves_text(game):
    chunks = []
    for index, (_, name) in enumerate(game.history):
        before = game.positions[index]
        if before.white:
            chunks.append(f"{before.number}.")
        elif index == 0:
            chunks.append(f"{before.number}...")
        chunks.append(name)
    return chunks


def write(game, tags=None, score=None):
    result = game.result()
    score = score or (result.score if result else "*")
    if score not in RESULTS:
        raise NotationError("Unknown score")
    actual_tags = dict(tags or {})
    actual_tags["Result"] = score
    initial = game.positions[0].fen()
    if initial != START:
        actual_tags["SetUp"] = "1"
        actual_tags["FEN"] = initial
    else:
        actual_tags.pop("SetUp", None)
        actual_tags.pop("FEN", None)
    lines = []
    for key, value in actual_tags.items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", key):
            raise NotationError("Invalid tag name")
        lines.append(f'[{key} "{escape(value)}"]')
    lines.append("")
    current = []
    for token in [*moves_text(game), score]:
        if current and len(" ".join([*current, token])) > 78:
            lines.append(" ".join(current))
            current = []
        current.append(token)
    lines.append(" ".join(current))
    return "\n".join(lines) + "\n"
