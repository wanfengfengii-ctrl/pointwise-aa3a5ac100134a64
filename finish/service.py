import json

from dispatch.requests import bind_request, read_request, save_request_outcome
from dispatch.status import (
    get_confirmed_entry, load_permit, received_outcome, record_confirmed_entry,
)
from exit.receipts import list_leave_receipts
from handover.lineup import project_lineup
from handover.tally import count_substitutions
from match.roster import TEAMS
from match.session import read_match
from match.storage import match_transaction
from wire import Problem, encode


def finish_match(db, link, match, request, *, clock):
    parameters = {'match': match}
    with match_transaction(db):
        occupied = read_request(db, request)
        if occupied is not None:
            if occupied['kind'] != 'finish' or occupied['parameters'] != parameters:
                raise Problem(409, 'finish_conflict')
        else:
            if db.execute('SELECT 1 FROM matches WHERE match = ?', (match,)).fetchone() is None:
                raise Problem(404, 'match_not_found')
            if db.execute('SELECT 1 FROM finishes WHERE match = ?', (match,)).fetchone() is not None:
                raise Problem(409, 'finish_conflict')
            bind_request(db, request, 'finish', parameters)
            db.execute("INSERT INTO finishes(request, match, stage) VALUES (?, ?, 'pending')",
                       (request, match))
    return resume_finish(db, link, request, clock=clock)


def _drive_gates(db, link, match, clock):
    rows = db.execute('SELECT gate FROM finish_gates WHERE match = ?', (match,)).fetchall()
    acknowledged = {row['gate'] for row in rows}
    pending = []
    for gate in link.addresses:
        if gate in acknowledged:
            continue
        reply = link.finish_match(gate, match, clock())
        if reply is None or reply.get('match') != match or reply.get('gate') != gate:
            pending.append(gate)
            continue
        recorded_ns = reply.get('recorded_ns')
        if not isinstance(recorded_ns, int):
            pending.append(gate)
            continue
        with match_transaction(db):
            db.execute(
                'INSERT OR IGNORE INTO finish_gates(match, gate, recorded_ns) VALUES (?, ?, ?)',
                (match, gate, recorded_ns),
            )
        acknowledged.add(gate)
    return pending


def _reconcile_gate(db, link, match, gate):
    """Confirm every permit directed at an already-stopped gate."""
    rows = db.execute(
        'SELECT permit FROM permits WHERE match = ? AND gate = ? ORDER BY permit',
        (match, gate),
    ).fetchall()
    complete = True
    for row in rows:
        number = row['permit']
        if get_confirmed_entry(db, number) is not None:
            continue
        permit = load_permit(db, number)
        reply = link.read_outcome(gate, number)
        if reply is None:
            complete = False
            continue
        state = received_outcome(permit, reply)
        with match_transaction(db):
            if get_confirmed_entry(db, number) is not None:
                continue
            if state == 'used':
                if record_confirmed_entry(db, permit, reply.get('receipt')) is None:
                    complete = False
            elif state == 'mismatched':
                complete = False
            else:
                # stopped or unknown after the cutoff: no first admission can ever happen
                db.execute("UPDATE permits SET state = 'stopped' WHERE permit = ?", (number,))
    return complete


def resume_finish(db, link, request, *, clock=None):
    bound = read_request(db, request)
    if bound['outcome'] is not None:
        return bound['outcome']
    match = bound['parameters']['match']
    pending = _drive_gates(db, link, match, clock or _zero_clock)
    if not pending:
        for gate in link.addresses:
            if not _reconcile_gate(db, link, match, gate):
                pending.append(gate)
    if pending:
        return {'status': 'pending', 'match': match,
                'pending_gates': sorted(set(pending))}
    with match_transaction(db):
        completed = read_request(db, request)['outcome']
        if completed is not None:
            return completed
        view = _finish_view(db, match)
        number = f'B:{request}'
        result = {'status': 'finished', 'book': number, **view}
        db.execute('INSERT INTO books VALUES (?, ?, ?)', (number, match, encode(result)))
        db.execute("UPDATE finishes SET stage = 'finished' WHERE request = ?", (request,))
        db.execute("UPDATE matches SET stage = 'closed' WHERE match = ?", (match,))
        save_request_outcome(db, request, result)
        return result


def _zero_clock():
    return 0


def _finish_view(db, match):
    session = read_match(db, match)
    facts = list_leave_receipts(db, match)
    rows = db.execute(
        'SELECT body FROM confirmed_entries WHERE match = ? ORDER BY receipt', (match,),
    ).fetchall()
    facts += [json.loads(row['body']) for row in rows]
    view = project_lineup(session, facts)
    counts = count_substitutions(match, TEAMS, view['actions'])
    return {
        'match': match,
        'teams': {team: {'lineup': view['lineups'][team], 'substitutions': counts[team]}
                  for team in TEAMS},
        'pending': [],
        'actions': view['actions'],
        'open_vacancies': view['open_vacancies'],
    }
