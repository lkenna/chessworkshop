"""A local browser desk for a single chess game, backed by the terminal engine."""

from dataclasses import asdict
from pathlib import Path
from random import Random
from threading import Lock

from .board import Board, label, square
from .cli import finish
from .game import Game
from .analysis import Inventory
from .geometry import describe_square
from .notation import read, write
from .players import STYLES, choose


class StalePosition(ValueError):
    pass


class Desk:
    def __init__(self, board=None, seed=None):
        self.game = Game(board)
        self.rng = Random(seed)
        self.revision = 0
        self.lock = Lock()

    def position(self, index=None):
        g = self.game
        if index is None:
            index = len(g.history)
        if type(index) is not int or not 0 <= index <= len(g.history):
            raise ValueError("Unknown move number")
        b = g.positions[index]
        live = index == len(g.history)
        result = g.result() if live else None
        moves = []
        if live and not result:
            for m in g.moves:
                moves.append(
                    dict(
                        code=str(m),
                        start=label(m.start),
                        end=label(m.end),
                        promotion=m.promotion,
                        san=g.notation(m),
                    )
                )
        return dict(
            revision=self.revision,
            cursor=index,
            move_number=b.number,
            material=Inventory.count(b).balance,
            last_move=g.history[index - 1][1] if index else None,
            captured=self.captured(index),
            total=len(g.history),
            board=list(b.cells),
            white=b.white,
            check=b.checked(b.white),
            fen=b.fen(),
            moves=moves,
            history=[dict(code=str(m), san=name) for m, name in g.history],
            claims=g.claims() if live and not result else [],
            result=asdict(result) if result else None,
        )

    def captured(self, index):
        pieces = []
        for ply, (move, _) in enumerate(self.game.history[:index]):
            before = self.game.positions[ply]
            target = before.cells[move.end]
            if target != ".":
                pieces.append(target)
            elif (
                before.cells[move.start].lower() == "p"
                and move.start % 8 != move.end % 8
            ):
                pieces.append("p" if before.white else "P")
        return pieces

    def snapshot(self, index=None):
        with self.lock:
            return self.position(index)

    def instruction(self, body):
        action = body.get("action")
        with self.lock:
            if body.get("revision") != self.revision:
                raise StalePosition(
                    "The board changed. Refresh and choose a move again."
                )
            if action == "play":
                move = self.game.parse(body.get("move", ""))
                reply = body.get("reply")
                if reply is not None and reply not in STYLES:
                    raise ValueError("Unknown computer style")
                self.game.play(move)
                if reply is not None and not self.game.result():
                    if self.game.claims():
                        self.game.claim()
                    else:
                        self.game.play(choose(self.game, reply, self.rng))
            elif action == "bot":
                if self.game.result():
                    raise ValueError("The game has ended")
                style = body.get("style", "active")
                self.game.play(choose(self.game, style, self.rng))
            elif action == "undo":
                self.game.undo()
            elif action == "claim":
                self.game.claim()
            elif action == "new":
                self.game = Game(Board.read(body["fen"])) if body.get("fen") else Game()
            elif action == "import":
                imported = read(body.get("pgn", ""))
                self.game = imported.game
            elif action == "finish":
                style = body.get("style", "active")
                if style not in STYLES:
                    raise ValueError("Unknown computer style")
                outcome = finish(self.game, self.rng, style, style, 200)
                self.revision += 1
                return dict(self.position(), notice=outcome.reason)
            else:
                raise ValueError("Unknown command")
            self.revision += 1
            return self.position()

    def describe(self, name):
        with self.lock:
            return describe_square(self.game, square(name))

    def export(self):
        with self.lock:
            return write(self.game)


def run_server(port, board=None, seed=None, open_browser=False):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    from urllib.parse import urlparse, parse_qs

    desk = Desk(board, seed)
    assets = Path(__file__).with_name("web")
    routes = {
        "/": ("index.html", "text/html; charset=utf-8"),
        "/style.css": ("style.css", "text/css"),
        "/board.js": ("board.js", "text/javascript"),
    }

    class Handler(BaseHTTPRequestHandler):
        def send_content(self, code, data, kind):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def send_json(self, code, value):
            self.send_content(code, json.dumps(value).encode(), "application/json")

        def do_GET(self):
            url = urlparse(self.path)
            params = parse_qs(url.query)
            try:
                if url.path in routes:
                    filename, kind = routes[url.path]
                    self.send_content(200, (assets / filename).read_bytes(), kind)
                elif url.path == "/position":
                    index = int(params["index"][0]) if "index" in params else None
                    self.send_json(200, desk.snapshot(index))
                elif url.path == "/inspect":
                    self.send_json(200, desk.describe(params.get("square", [""])[0]))
                elif url.path == "/notation":
                    self.send_content(
                        200, desk.export().encode(), "text/plain; charset=utf-8"
                    )
                else:
                    self.send_error(404)
            except (TypeError, ValueError) as exc:
                self.send_json(400, dict(error=str(exc)))

        def do_POST(self):
            if self.path != "/order":
                self.send_error(404)
                return
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                self.send_error(415)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536:
                    raise ValueError("Request exceeds the desk's size limit")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("Expected a JSON object")
                self.send_json(200, desk.instruction(body))
            except StalePosition as exc:
                self.send_json(409, dict(error=str(exc)))
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                self.send_json(400, dict(error=str(exc)))

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"Chess board: http://127.0.0.1:{server.server_port}", flush=True)
        if open_browser:
            import webbrowser

            webbrowser.open(f"http://127.0.0.1:{server.server_port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
