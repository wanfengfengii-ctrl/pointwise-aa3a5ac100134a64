import argparse
import time
from contextlib import closing
from http.server import ThreadingHTTPServer

from dispatch.assign import assign_gate
from dispatch.gate_link import GateLink
from dispatch.status import lookup_request
from dispatch.transfer import move_assignment
from exit.record import record_leave
from finish.service import finish_match
from handover.book import read_book, seal_book
from handover.reconcile import read_current
from match.session import open_match
from match.storage import connect_match_store, initialize_match_store
from wire import JsonHandler, Problem, fields, identifiers


class DeskHandler(JsonHandler):
    def route(self, method, path, data):
        server = self.server
        link = server.gate_link
        with closing(connect_match_store(server.db_path)) as db:
            return 200, self.handle_business(db, link, method, path, data)

    def handle_business(self, db, link, method, path, data):
        route = method, path
        if route == ('POST', '/open'):
            return open_match(db, *fields(data, 'match', 'rosters', 'starters'))
        if route == ('POST', '/leave'):
            gate = self.headers.get('X-Registration-Gate')
            if gate is not None:
                link.require_gate(gate)
            return record_leave(db, link, *identifiers(data, 'match', 'occurrence', 'request'),
                                gate=gate, clock=self.server.clock)
        if route == ('POST', '/assign'):
            return assign_gate(db, link, *identifiers(data, 'vacancy', 'player', 'gate', 'request'))
        if route == ('POST', '/move'):
            return move_assignment(db, link, *identifiers(data, 'permit', 'gate', 'request'))
        if route == ('GET', '/lookup'):
            return lookup_request(db, link, *identifiers(data, 'request'))
        if route == ('GET', '/current'):
            return read_current(db, link, *identifiers(data, 'match', 'team'))
        if route == ('POST', '/book'):
            return seal_book(db, link, *identifiers(data, 'match', 'request'))
        if route == ('POST', '/finish'):
            return finish_match(db, link, *identifiers(data, 'match', 'request'),
                                clock=self.server.clock)
        if route == ('GET', '/book'):
            return read_book(db, *identifiers(data, 'book'))
        raise Problem(404, 'route_not_found')


def serve_desk(path, gates, port=0, *, clock=time.time_ns):
    link = GateLink(gates)
    initialize_match_store(path)
    server = ThreadingHTTPServer(('127.0.0.1', port), DeskHandler)
    server.db_path = path
    server.gate_link = link
    server.clock = clock
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the substitution desk')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--gate', action='append', required=True, metavar='NAME=URL')
    args = parser.parse_args()
    try:
        gates = dict(item.split('=', 1) for item in args.gate)
        if len(gates) != len(args.gate):
            raise ValueError('duplicate gate name')
        server = serve_desk(args.db, gates, args.port)
    except ValueError as error:
        parser.error(str(error))
    with server:
        print(f'Desk listening on {server.server_address}', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
