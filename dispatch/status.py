import json

from dispatch.requests import read_request, save_request_outcome
from exit.vacancies import consume_vacancy, get_vacancy
from match.storage import match_transaction
from wire import Problem, encode


PERMIT_FIELDS = ('permit', 'match', 'team', 'vacancy', 'player', 'gate')


def permit_binding(permit):
    return {field: permit[field] for field in PERMIT_FIELDS}


def load_permit(db, permit):
    row = db.execute('SELECT * FROM permits WHERE permit = ?', (permit,)).fetchone()
    return None if row is None else dict(row)


def register_permit(db, permit, vacancy, player, gate):
    binding = dict(permit=permit, match=vacancy['match'], team=vacancy['team'],
                   vacancy=vacancy['vacancy'], player=player, gate=gate)
    db.execute(
        'INSERT INTO permits(permit, match, team, vacancy, player, gate, state) '
        'VALUES (:permit, :match, :team, :vacancy, :player, :gate, \'issued\')',
        binding,
    )
    return binding


def received_outcome(permit, reply):
    if not reply or reply.get('state') == 'unknown':
        return None
    if reply.get('permit') != permit_binding(permit):
        return 'mismatched'
    state = reply.get('state')
    return state if state in ('active', 'used', 'stopped') else 'mismatched'


def delivery_status(db, link, request, permit, success):
    previous = read_request(db, request)['outcome']
    if previous is not None:
        return previous
    original = load_permit(db, permit)
    binding = permit_binding(original)
    reply = link.deliver_permit(binding)
    state = received_outcome(original, reply)
    with match_transaction(db):
        previous = read_request(db, request)['outcome']
        if previous is not None:
            return previous
        if state == 'used':
            if record_confirmed_entry(db, original, reply.get('receipt')) is None:
                return {'status': 'pending', 'vacancy': binding['vacancy']}
        elif state != 'active':
            finishing = db.execute('SELECT 1 FROM finishes WHERE match = ?',
                                   (binding['match'],)).fetchone() is not None
            if finishing:
                # after the stop cutoff a stopped or late delivery can never be
                # first-admitted, so the original request must not report success
                db.execute("UPDATE permits SET state = 'stopped' WHERE permit = ?", (permit,))
                return {'status': 'pending', 'vacancy': binding['vacancy']}
            if state in ('mismatched', 'stopped'):
                flag_evidence(db, permit, 'unexpected_delivery_outcome')
            return {'status': 'pending', 'vacancy': binding['vacancy']}
        db.execute('UPDATE permits SET delivered = 1 WHERE permit = ?', (permit,))
        outcome = {'status': success, 'permit': binding}
        save_request_outcome(db, request, outcome)
        return outcome


def flag_evidence(db, permit, reason):
    db.execute('INSERT OR IGNORE INTO evidence_issues VALUES (?, ?)', (permit, reason))


def _valid_receipt(permit, receipt):
    if not isinstance(receipt, dict):
        return False
    if any(receipt.get(key) != permit[key] for key in PERMIT_FIELDS):
        return False
    number = permit['permit']
    return (
        receipt.get('id') == f'E:{number}' and receipt.get('kind') == 'entry'
        and receipt.get('occurrence') == f'entry:{number}'
        and receipt.get('source') == f"gate:{permit['gate']}"
        and type(receipt.get('sequence')) is int and receipt['sequence'] > 0
        and type(receipt.get('recorded_ns')) is int
    )


def get_confirmed_entry(db, permit):
    row = db.execute('SELECT body FROM confirmed_entries WHERE permit = ?', (permit,)).fetchone()
    return None if row is None else json.loads(row['body'])


def record_confirmed_entry(db, permit, receipt):
    number = permit['permit']
    if not _valid_receipt(permit, receipt):
        flag_evidence(db, number, 'receipt_binding_mismatch')
        return None
    previous = get_confirmed_entry(db, number)
    if previous == receipt:
        return previous
    if previous is not None:
        flag_evidence(db, number, 'conflicting_original_receipt')
        return None
    if not consume_vacancy(db, permit['vacancy'], number, receipt['id']):
        flag_evidence(db, number, 'conflicting_vacancy_receipt')
        return None
    db.execute(
        'INSERT INTO confirmed_entries VALUES (?, ?, ?, ?, ?)',
        (number, receipt['id'], permit['vacancy'], permit['match'], encode(receipt)),
    )
    db.execute("UPDATE permits SET state = 'used' WHERE permit = ?", (number,))
    return receipt


def refresh_assignment(db, link, number):
    permit = load_permit(db, number)
    if permit is None:
        return None
    reply = link.read_outcome(permit['gate'], number)
    state = received_outcome(permit, reply)
    if state in ('used', 'mismatched'):
        with match_transaction(db):
            if state == 'used':
                return record_confirmed_entry(db, permit, reply.get('receipt'))
            flag_evidence(db, number, 'outcome_binding_mismatch')
    return get_confirmed_entry(db, number)


def refresh_match(db, link, match):
    rows = db.execute('SELECT permit FROM permits WHERE match = ? ORDER BY permit', (match,)).fetchall()
    for row in rows:
        refresh_assignment(db, link, row['permit'])


def list_confirmed_entries(db, match):
    rows = db.execute('SELECT body FROM confirmed_entries WHERE match = ? ORDER BY receipt', (match,))
    return [json.loads(row['body']) for row in rows]


def pending_vacancies(db, match):
    rows = db.execute(
        "SELECT v.vacancy, v.team, p.gate, p.permit, 'unconfirmed_outcome' AS reason "
        'FROM vacancies v JOIN permits p ON p.permit = v.active_permit '
        'WHERE v.match = ? AND v.receipt IS NULL '
        'UNION ALL SELECT p.vacancy, p.team, p.gate, p.permit, i.reason '
        'FROM evidence_issues i JOIN permits p USING (permit) WHERE p.match = ? '
        'ORDER BY vacancy, permit, reason',
        (match, match),
    )
    return [dict(row) for row in rows]


def reserved_players(db, match, team):
    rows = db.execute(
        'SELECT p.player FROM vacancies v JOIN permits p ON p.permit = v.active_permit '
        'WHERE v.match = ? AND v.team = ? AND v.receipt IS NULL',
        (match, team),
    )
    return {row['player'] for row in rows}


def lookup_request(db, link, request):
    original = read_request(db, request)
    if original is None:
        raise Problem(404, 'request_not_found')
    if original['kind'] == 'assign':
        permit = f'P:{request}'
        receipt = refresh_assignment(db, link, permit)
        if receipt is not None:
            return {'status': 'admitted', 'receipt': receipt}
        return delivery_status(db, link, request, permit, 'assigned')
    if original['outcome'] is not None:
        return original['outcome']
    if original['kind'] == 'move':
        from dispatch.transfer import resume_move
        return resume_move(db, link, request)
    if original['kind'] == 'book':
        from handover.book import seal_book
        return seal_book(db, link, original['parameters']['match'], request)
    if original['kind'] == 'finish':
        from finish.service import resume_finish
        return resume_finish(db, link, request)
    raise RuntimeError('incomplete local request')
