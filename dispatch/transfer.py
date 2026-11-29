from dispatch.requests import bind_request, read_request, save_request_outcome
from dispatch.status import (
    delivery_status, flag_evidence, get_confirmed_entry, load_permit, received_outcome,
    record_confirmed_entry, register_permit,
)
from exit.vacancies import get_vacancy, reserve_vacancy
from match.lifecycle import require_open_match, require_playing
from match.session import read_match
from match.storage import match_transaction
from wire import Problem, encode


def move_assignment(db, link, permit, gate, request):
    link.require_gate(gate)
    parameters = {'permit': permit, 'gate': gate}
    with match_transaction(db):
        previous = bind_request(db, request, 'move', parameters)
        if previous is None:
            original = load_permit(db, permit)
            if original is None:
                raise Problem(404, 'permit_not_found')
            require_playing(read_match(db, original['match']))
            require_open_match(db, original['match'])
            if gate == original['gate']:
                raise Problem(409, 'same_gate')
            if db.execute('SELECT 1 FROM moves WHERE original = ?', (permit,)).fetchone():
                raise Problem(409, 'move_already_requested')
            slot = get_vacancy(db, original['vacancy'])
            if slot['active_permit'] != permit or not original['delivered']:
                raise Problem(409, 'permit_not_current')
            db.execute('INSERT INTO moves(request, original) VALUES (?, ?)', (request, permit))
    return resume_move(db, link, request)


def _resume_original(db, link, request, original, receiver_gate):
    number = original['permit']
    vacancy = original['vacancy']
    stored = get_confirmed_entry(db, number)
    reply = None if stored else link.settle_permit(original['gate'], number)
    state = received_outcome(original, reply)
    with match_transaction(db):
        completed = read_request(db, request)['outcome']
        if completed is not None:
            return completed, None
        move = db.execute('SELECT receiver FROM moves WHERE request = ?', (request,)).fetchone()
        if move['receiver'] is not None:
            return None, move['receiver']
        receipt = get_confirmed_entry(db, number)
        if receipt is None and state == 'used':
            receipt = record_confirmed_entry(db, original, reply.get('receipt'))
        if receipt is not None:
            outcome = {'status': 'admitted', 'receipt': receipt}
            db.execute('UPDATE moves SET settlement = ? WHERE request = ?', (encode(outcome), request))
            save_request_outcome(db, request, outcome)
            return outcome, None
        if state != 'stopped':
            if state == 'mismatched':
                flag_evidence(db, number, 'settlement_binding_mismatch')
            return {'status': 'pending', 'vacancy': vacancy}, None
        slot = get_vacancy(db, vacancy)
        if slot['receipt'] is not None or slot['active_permit'] != number:
            flag_evidence(db, number, 'settlement_vacancy_conflict')
            return {'status': 'pending', 'vacancy': vacancy}, None
        require_open_match(db, original['match'])
        receiver = f'P:{request}'
        register_permit(db, receiver, slot, original['player'], receiver_gate)
        reserve_vacancy(db, vacancy, receiver, previous=number)
        db.execute("UPDATE permits SET state = 'stopped' WHERE permit = ?", (number,))
        db.execute(
            'UPDATE moves SET settlement = ?, receiver = ? WHERE request = ?',
            (encode(reply), receiver, request),
        )
        return None, receiver


def resume_move(db, link, request):
    bound = read_request(db, request)
    if bound['outcome'] is not None:
        return bound['outcome']
    move = db.execute('SELECT original, receiver FROM moves WHERE request = ?', (request,)).fetchone()
    receiver = move['receiver']
    if receiver is None:
        original = load_permit(db, move['original'])
        outcome, receiver = _resume_original(db, link, request, original, bound['parameters']['gate'])
        if outcome is not None:
            return outcome
    return delivery_status(db, link, request, receiver, 'moved')
