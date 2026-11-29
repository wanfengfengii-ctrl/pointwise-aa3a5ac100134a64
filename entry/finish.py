from entry.storage import gate_transaction
from wire import Problem


def close_match(db, gate, match, recorded_ns):
    if not isinstance(recorded_ns, int):
        raise Problem(400, 'invalid_recorded_ns')
    with gate_transaction(db):
        row = db.execute('SELECT recorded_ns FROM closed_matches WHERE match = ?', (match,)).fetchone()
        if row is not None:
            stored = row['recorded_ns']
        else:
            db.execute('INSERT INTO closed_matches(match, recorded_ns) VALUES (?, ?)',
                       (match, recorded_ns))
            db.execute("UPDATE permits SET state = 'stopped' WHERE match = ? AND state = 'active'",
                       (match,))
            stored = recorded_ns
        return {'status': 'stopped', 'match': match, 'gate': gate, 'recorded_ns': stored}


def is_match_closed(db, match):
    return db.execute('SELECT 1 FROM closed_matches WHERE match = ?', (match,)).fetchone() is not None
