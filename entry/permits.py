from entry.storage import gate_transaction
from match.roster import TEAMS
from wire import Problem, identifiers


BINDING_FIELDS = ('permit', 'match', 'team', 'vacancy', 'player', 'gate')


def binding_of(permit):
    return {field: permit[field] for field in BINDING_FIELDS}


def get_permit(db, permit):
    row = db.execute('SELECT * FROM permits WHERE permit = ?', (permit,)).fetchone()
    return None if row is None else dict(row)


def install_permit(db, gate, data):
    identifiers(data, *BINDING_FIELDS)
    if data['gate'] != gate:
        raise Problem(409, 'wrong_gate')
    if data['team'] not in TEAMS:
        raise Problem(400, 'invalid_team')
    with gate_transaction(db):
        original = get_permit(db, data['permit'])
        if original is None:
            db.execute(
                'INSERT INTO permits VALUES (:permit, :match, :team, :vacancy, :player, :gate, \'active\')',
                data,
            )
        elif binding_of(original) != data:
            raise Problem(409, 'permit_binding_conflict')
        return get_permit(db, data['permit'])


def save_permit_state(db, permit, state):
    if state not in ('used', 'stopped'):
        raise ValueError('expected a terminal gate state')
    changed = db.execute("UPDATE permits SET state = ? WHERE permit = ? AND state = 'active'", (state, permit))
    if changed.rowcount != 1:
        raise RuntimeError('permit lost its first-use state inside the gate transaction')
