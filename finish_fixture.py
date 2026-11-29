import json
import threading
from contextlib import contextmanager
from unittest.mock import patch

from tests.support import Game, ReplyControl


class GateTraffic(ReplyControl):
    def __init__(self):
        super().__init__()
        self.held = {}
        self.lost_phases = set()

    def hold_delivery(self, vacancy):
        with self.lock:
            if vacancy in self.held:
                raise ValueError(f"already holding delivery for {vacancy}")
            self.held[vacancy] = None

    def release_delivery(self, game, gate, vacancy):
        with self.lock:
            payload = self.held[vacancy]
            if payload is None:
                raise AssertionError(f"no delivery captured for {vacancy}")
            del self.held[vacancy]
        return payload["permit"], game.send("/internal/permit", payload, gate=gate)

    def lose_internal(self, phase, enabled=True):
        if phase not in ("before", "after"):
            raise ValueError("expected before or after")
        with self.lock:
            if enabled:
                self.lost_phases.add(phase)
            else:
                self.lost_phases.discard(phase)

    def take(self, phase, path, data):
        with self.lock:
            vacancy = data.get("vacancy")
            if (phase, path) == ("before", "/internal/permit") and vacancy in self.held:
                if self.held[vacancy] is None:
                    self.held[vacancy] = data.copy()
                elif self.held[vacancy] != data:
                    raise AssertionError(f"changed payload for held delivery {vacancy}")
                return True
            if path.startswith("/internal/") and phase in self.lost_phases:
                return True
        return super().take(phase, path, data)


@contextmanager
def pause_reply(target, method, matches, *, timeout=5):
    original = getattr(target, method)
    reached = threading.Event()
    resume = threading.Event()
    lock = threading.Lock()

    def wrapped(*args, **kwargs):
        reply = original(*args, **kwargs)
        with lock:
            paused = not reached.is_set() and matches(*args, **kwargs)
            if paused:
                reached.set()
        if paused and not resume.wait(timeout):
            raise TimeoutError(f"fixture did not release {method}")
        return reply

    with patch.object(target, method, wrapped):
        try:
            yield reached, resume
        finally:
            resume.set()


def make_game():
    game = Game()
    game.controls = {gate: GateTraffic() for gate in game.controls}
    return game


def ok(reply):
    if reply is None or reply[0] != 200:
        raise AssertionError(f"expected HTTP 200, got {reply!r}")
    return reply[1]


def run_rehearsal():
    with make_game() as game:
        opened = ok(game.open())
        old_book = ok(game.book("before-shift"))
        h1, h2 = (member["occurrence"] for member in opened["lineups"]["home"][:2])
        left_a = ok(game.leave(h1, "leave-a", gate="A"))["receipt"]["vacancy"]
        left_b = ok(game.leave(h2, "leave-b", gate="B"))["receipt"]["vacancy"]
        a, b = game.controls["A"], game.controls["B"]
        permit_a = ok(game.assign(left_a, "X", "A", "a"))["permit"]["permit"]
        b.hold_delivery(left_b)
        pending_assign = ok(game.assign(left_b, "Y", "B", "b"))
        assert pending_assign["status"] == "pending", pending_assign
        a.drop("after", "/admit", times=1, permit=permit_a)
        a.drop("after", "/internal/outcome", permit=permit_a)
        assert game.admit("A", permit_a, "scan-a") is None
        pending_book = ok(game.book("live-shift"))
        assert pending_book["status"] == "pending" and "book" not in pending_book, pending_book
        game.reopen()
        original = ok(game.lookup("scan-a", gate="A"))["receipt"]
        assert original["player"] == "X", original
        permit_b, delivered = b.release_delivery(game, "B", left_b)
        ok(delivered)
        other = ok(game.admit("B", permit_b, "scan-b"))["receipt"]
        assert other["player"] == "Y", other
        a.clear()
        live_book = ok(game.lookup("live-shift"))
        receipts = [action for action in live_book["actions"] if action["kind"] == "entry"]
        assert receipts == [original, other], receipts
        assert live_book["teams"]["home"]["substitutions"] == 2
        assert ok(game.send("/book", book=old_book["book"])) == old_book
        return {"pending_book": pending_book, "live_book": live_book, "old_book": old_book["book"]}


if __name__ == "__main__":
    print(json.dumps(run_rehearsal(), ensure_ascii=False, sort_keys=True))
