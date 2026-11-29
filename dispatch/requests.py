import json

from wire import Problem, encode


def read_request(db, request):
    row = db.execute('SELECT * FROM requests WHERE request = ?', (request,)).fetchone()
    if row is None:
        return None
    return {
        'kind': row['kind'], 'parameters': json.loads(row['parameters']),
        'outcome': None if row['outcome'] is None else json.loads(row['outcome']),
    }


def bind_request(db, request, kind, parameters):
    previous = read_request(db, request)
    if previous is not None:
        if previous['kind'] != kind or previous['parameters'] != parameters:
            raise Problem(409, 'request_conflict')
        return previous
    db.execute(
        'INSERT INTO requests(request, kind, parameters) VALUES (?, ?, ?)',
        (request, kind, encode(parameters)),
    )
    return None


def save_request_outcome(db, request, outcome):
    changed = db.execute(
        'UPDATE requests SET outcome = ? WHERE request = ? AND outcome IS NULL',
        (encode(outcome), request),
    )
    if changed.rowcount != 1 and read_request(db, request)['outcome'] != outcome:
        raise RuntimeError('conflicting original request outcome')
