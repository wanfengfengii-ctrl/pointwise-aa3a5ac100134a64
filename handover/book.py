import json

from dispatch.requests import bind_request, read_request, save_request_outcome
from dispatch.status import refresh_match
from handover.reconcile import inspect_match
from match.storage import match_transaction
from wire import Problem, encode


def seal_book(db, link, match, request):
    parameters = {'match': match}
    with match_transaction(db):
        previous = bind_request(db, request, 'book', parameters)
        if previous is not None and previous['outcome'] is not None:
            return previous['outcome']
        if db.execute('SELECT 1 FROM matches WHERE match = ?', (match,)).fetchone() is None:
            raise Problem(404, 'match_not_found')
    refresh_match(db, link, match)
    with match_transaction(db):
        completed = read_request(db, request)['outcome']
        if completed is not None:
            return completed
        view = inspect_match(db, match)
        if view['pending']:
            return {'status': 'pending', 'match': match, 'pending': view['pending']}
        number = f'B:{request}'
        result = {'status': 'sealed', 'book': number, **view}
        db.execute('INSERT INTO books VALUES (?, ?, ?)', (number, match, encode(result)))
        save_request_outcome(db, request, result)
        return result


def read_book(db, number):
    row = db.execute('SELECT body FROM books WHERE book = ?', (number,)).fetchone()
    if row is None:
        raise Problem(404, 'book_not_found')
    return json.loads(row['body'])
