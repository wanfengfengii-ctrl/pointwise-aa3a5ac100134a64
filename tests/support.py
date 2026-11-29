import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

from dispatch.http import serve_desk
from entry.http import GateHandler, serve_gate
from wire import exchange


SAMPLE = Path(__file__).resolve().parents[1] / 'samples' / 'm17.json'


class ReplyControl:
    def __init__(self):
        self.rules = []
        self.lock = threading.Lock()

    def drop(self, phase, path, *, times=None, **parameters):
        with self.lock:
            self.rules.append((phase, path, times, parameters))

    def clear(self):
        with self.lock:
            self.rules.clear()

    def take(self, phase, path, data):
        with self.lock:
            for index, (when, target, times, parameters) in enumerate(self.rules):
                if (when, target) != (phase, path) or any(data.get(key) != value for key, value in parameters.items()):
                    continue
                if times == 1:
                    self.rules.pop(index)
                elif times is not None:
                    self.rules[index] = when, target, times - 1, parameters
                return True
        return False


class ControlledGate(GateHandler):
    def dispatch_json(self, method, path, data):
        control = self.server.reply_control
        if control.take('before', path, data):
            self.close_connection = True
            return
        status, result = self.route(method, path, data)
        if control.take('after', path, data):
            self.close_connection = True
            return
        self.send_json(status, result)


class Clock:
    def __init__(self):
        self.now = 0
        self.lock = threading.Lock()

    def __call__(self):
        with self.lock:
            self.now += 10
            return self.now

    def set(self, value):
        with self.lock:
            self.now = value


def url(server):
    return f'http://127.0.0.1:{server.server_port}'


class Game:
    def __init__(self):
        self.sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        self.clock = Clock()
        self.controls = {gate: ReplyControl() for gate in ('A', 'B')}
        self.servers = []
        self.threads = []

    def __enter__(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        try:
            self.start()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc):
        try:
            self.stop()
        finally:
            self.directory.cleanup()

    def start(self):
        self.gates = {}
        for gate in self.controls:
            station = serve_gate(self.root / f'{gate}.sqlite', gate, clock=self.clock, handler=ControlledGate)
            station.reply_control = self.controls[gate]
            self.servers.append(station)
            self.gates[gate] = station
        addresses = {gate: url(server) for gate, server in self.gates.items()}
        self.desk = serve_desk(self.root / 'desk.sqlite', addresses, clock=self.clock)
        self.servers.append(self.desk)
        for station in self.gates.values():
            station.desk_url = url(self.desk)
        for server in self.servers:
            thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
            thread.start()
            self.threads.append(thread)

    def stop(self):
        for server in self.servers[:len(self.threads)]:
            server.shutdown()
        for thread in self.threads:
            thread.join()
        for server in self.servers:
            server.server_close()
        self.servers.clear()
        self.threads.clear()

    def reopen(self):
        self.stop()
        self.start()

    def send(self, path, data=None, *, gate=None, **query):
        server = self.desk if gate is None else self.gates[gate]
        address = url(server) + path
        if query:
            address += '?' + urlencode(query)
        return exchange(address, data, timeout=8)

    def open(self, data=None):
        return self.send('/open', self.sample['opening'] if data is None else data)

    def current(self, team='home'):
        return self.send('/current', match=self.sample['opening']['match'], team=team)

    def leave(self, occurrence, request, *, gate='A'):
        return self.send('/leave', {'match': self.sample['opening']['match'],
                                    'occurrence': occurrence, 'request': request}, gate=gate)

    def assign(self, vacancy, player, gate, request):
        return self.send('/assign', {'vacancy': vacancy, 'player': player, 'gate': gate, 'request': request})

    def move(self, permit, gate, request):
        return self.send('/move', {'permit': permit, 'gate': gate, 'request': request})

    def admit(self, gate, permit, request, *, station=None):
        return self.send('/admit', {'gate': gate, 'permit': permit, 'request': request}, gate=station or gate)

    def lookup(self, request, *, gate=None):
        return self.send('/lookup', gate=gate, request=request)

    def book(self, request):
        return self.send('/book', {'match': self.sample['opening']['match'], 'request': request})

    def finish(self, request, *, match=None):
        return self.send('/finish', {'match': match or self.sample['opening']['match'],
                                     'request': request})


class HttpCase(unittest.TestCase):
    def setUp(self):
        self.game = self.enterContext(Game())

    def response(self, reply, status=200):
        self.assertIsNotNone(reply, 'HTTP reply missing')
        actual, body = reply
        self.assertEqual(actual, status, body)
        return body

    def occurrence(self, player, team='home'):
        lineup = self.response(self.game.current(team))['lineup']
        return next(member['occurrence'] for member in lineup if member['player'] == player)

    def leave(self, player, request, *, gate='A'):
        return self.response(self.game.leave(self.occurrence(player), request, gate=gate))['receipt']

    def assign(self, vacancy, player, gate, request):
        result = self.response(self.game.assign(vacancy, player, gate, request))
        self.assertEqual(result['status'], 'assigned')
        return result['permit']['permit']

    def players(self, view):
        return [member['player'] for member in view['lineup']]
