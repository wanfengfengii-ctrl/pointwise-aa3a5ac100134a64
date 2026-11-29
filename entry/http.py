import argparse
import time
from contextlib import closing
from http.server import ThreadingHTTPServer

from entry.admit import admit_player
from entry.finish import close_match
from entry.permits import install_permit
from entry.receipts import find_admit_request
from entry.settle import read_permit_outcome, settle_permit
from entry.storage import connect_gate_store, register_gate_identity
from wire import JsonHandler, Problem, exchange, fields, identifiers, loopback_url, text


class GateHandler(JsonHandler):
    def route(self, method, path, data):
        server = self.server
        if (method, path) == ('POST', '/leave'):
            identifiers(data, 'match', 'occurrence', 'request')
            if server.desk_url is None:
                raise Problem(503, 'desk_unavailable')
            reply = exchange(server.desk_url + '/leave', data, headers={'X-Registration-Gate': server.gate})
            if reply is None:
                raise Problem(503, 'desk_unavailable')
            return reply
        with closing(connect_gate_store(server.db_path)) as db:
            if (method, path) == ('POST', '/admit'):
                gate, permit, request = identifiers(data, 'gate', 'permit', 'request')
                receipt = admit_player(db, server.gate, gate, permit, request, clock=server.clock)
                return 200, {'status': 'admitted', 'receipt': receipt}
            if (method, path) == ('GET', '/lookup'):
                request, = identifiers(data, 'request')
                return 200, {'status': 'admitted', 'receipt': find_admit_request(db, request)}
            if (method, path) == ('POST', '/internal/permit'):
                installed = install_permit(db, server.gate, data)
                return 200, read_permit_outcome(db, installed['permit'])
            if (method, path) == ('POST', '/internal/finish'):
                match, recorded_ns = fields(data, 'match', 'recorded_ns')
                return 200, close_match(db, server.gate, text(match), recorded_ns)
            if (method, path) == ('POST', '/internal/settle'):
                permit, = identifiers(data, 'permit')
                return 200, settle_permit(db, permit)
            if (method, path) == ('GET', '/internal/outcome'):
                permit, = identifiers(data, 'permit')
                return 200, read_permit_outcome(db, permit)
        raise Problem(404, 'route_not_found')


def serve_gate(path, gate, port=0, *, desk_url=None, clock=time.time_ns, handler=GateHandler):
    text(gate)
    if not gate.isascii() or not gate.isprintable():
        raise ValueError('gate names must be printable ASCII for registration headers')
    address = None if desk_url is None else loopback_url(desk_url)
    with closing(connect_gate_store(path)) as db:
        register_gate_identity(db, gate)
    server = ThreadingHTTPServer(('127.0.0.1', port), handler)
    server.gate = gate
    server.db_path = path
    server.desk_url = address
    server.clock = clock
    return server


def main():
    parser = argparse.ArgumentParser(description='Run a pitch gate')
    parser.add_argument('--db', required=True)
    parser.add_argument('--gate', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--desk')
    args = parser.parse_args()
    with serve_gate(args.db, args.gate, args.port, desk_url=args.desk) as server:
        print(f'{args.gate} listening on {server.server_address}', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
