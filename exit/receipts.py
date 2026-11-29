import json

from wire import encode


def save_leave_receipt(db, request, match, team, player, occurrence, gate, recorded_ns):
    receipt = {
        'id': f'L:{request}', 'kind': 'leave', 'match': match, 'team': team,
        'player': player, 'occurrence': occurrence, 'vacancy': f'V:{request}',
        'gate': gate, 'source': 'desk', 'recorded_ns': recorded_ns,
    }
    cursor = db.execute(
        'INSERT INTO departures(request, match, occurrence, body) VALUES (?, ?, ?, ?)',
        (request, match, occurrence, encode(receipt)),
    )
    return dict(receipt, sequence=cursor.lastrowid)


def _load(row):
    return dict(json.loads(row['body']), sequence=row['sequence'])


def find_leave_receipt(db, request):
    row = db.execute('SELECT body, sequence FROM departures WHERE request = ?', (request,)).fetchone()
    return None if row is None else _load(row)


def list_leave_receipts(db, match):
    rows = db.execute('SELECT body, sequence FROM departures WHERE match = ? ORDER BY sequence', (match,))
    return [_load(row) for row in rows]
