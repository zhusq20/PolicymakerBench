"""The governor game on a local page. Standard library only.

    python3.12 -B -m governor_game.server            # http://127.0.0.1:8765
    PORT=9000 python3.12 -B -m governor_game.server

Finished terms are written to governor_game/plays/ so they can be scored again later.
"""

import json
import os
import random
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .session import HORIZON, SEEDS, Session, check, compose, family

HERE = Path(__file__).resolve().parent
PLAYS = HERE / "plays"
GAMES = {}


class Game:
    def __init__(self, region, live, player):
        self.id = secrets.token_hex(8)
        self.region, self.live, self.player = region, live, player
        self.session = Session(SEEDS[region])
        self.started = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.saved = False

    def state(self):
        # the seed stays on the server. The page only needs a label for the region
        out = self.session.state(score=self.live) | dict(id=self.id, region=self.region + 1, live=self.live)
        del out["seed"]
        return out

    def save(self):
        if self.saved or not self.session.finished:
            return
        PLAYS.mkdir(exist_ok=True)
        log = dict(started=self.started, finished=time.strftime("%Y-%m-%dT%H:%M:%S"), player=self.player,
                   live_score=self.live, **self.session.log())
        name = f"{self.started.replace(':', '')}-{self.session.seed}-{self.id}.json"
        (PLAYS / name).write_text(json.dumps(log, ensure_ascii=False, indent=1) + "\n")
        self.saved = True


def new(body):
    region = body.get("region")
    if region is None:
        region = random.randrange(len(SEEDS))
    else:
        region = int(region) - 1
        if not 0 <= region < len(SEEDS):
            raise ValueError("no such region")
    game = Game(region, bool(body.get("live", True)), str(body.get("player") or "")[:80])
    GAMES[game.id] = game
    return game.state()


def source_of(body):
    """The law in a request: five expressions, slider settings, or nothing."""
    if body.get("law") is not None:
        law = body["law"]
        return law if isinstance(law, str) else json.dumps(law, sort_keys=True)
    if body.get("coefficients") is not None:
        return compose(body["coefficients"], body.get("stop", 0.5))
    return None


def step(body):
    game = GAMES[body["id"]]
    source = source_of(body)
    if source is not None:
        reason = check(source)
        if reason:
            # caught before the quarter runs, so a typing slip does not cost the player a quarter
            return game.state() | dict(error=reason)
    game.session.step(source, max(1, min(HORIZON, int(body.get("quarters", 1)))))
    game.save()
    return game.state()


ROUTES = {
    "/api/new": new,
    "/api/step": step,
    "/api/compose": lambda body: dict(law=compose(body.get("coefficients", {}), body.get("stop", 0.5))),
    "/api/check": lambda body: dict(error=check(source_of(body) or "")),
    "/api/state": lambda body: GAMES[body["id"]].state(),
}


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, payload, kind="application/json"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self.reply(200, (HERE / "static/index.html").read_bytes(), "text/html")
        elif path == "/api/meta":
            self.reply(200, dict(regions=len(SEEDS), horizon=HORIZON, family=family()))
        else:
            self.reply(404, dict(error="not found"))

    def do_POST(self):
        route = ROUTES.get(self.path.split("?")[0])
        if route is None:
            return self.reply(404, dict(error="not found"))
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            self.reply(200, route(body))
        except KeyError:
            self.reply(404, dict(error="no such game. The server may have restarted"))
        except (ValueError, TypeError) as exc:
            self.reply(400, dict(error=str(exc)))

    def log_message(self, *args):
        pass


def main():
    port = int(os.environ.get("PORT", 8765))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"governor game on http://127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
