from entry.permits import binding_of
from wire import Problem


def bind_admit_request(db, request, permit):
    previous = db.execute('SELECT permit FROM admit_requests WHERE request = ?', (request,)).fetchone()
    if previous is None:
        db.execute('INSERT INTO admit_requests VALUES (?, ?)', (request, permit))
    elif previous['permit'] != permit:
        raise Problem(409, 'request_conflict')


def find_entry_receipt(db, permit):
    row = db.execute(
        'SELECT p.*, e.sequence, e.recorded_ns FROM entries e JOIN permits p USING (permit) '
        'WHERE e.permit = ?', (permit,),
    ).fetchone()
    if row is None:
        return None
    return dict(
        binding_of(row), id=f'E:{permit}', kind='entry', occurrence=f'entry:{permit}',
        source=f"gate:{row['gate']}", sequence=row['sequence'], recorded_ns=row['recorded_ns'],
    )


def save_entry_receipt(db, permit, recorded_ns):
    db.execute('INSERT INTO entries(permit, recorded_ns) VALUES (?, ?)', (permit, recorded_ns))
    return find_entry_receipt(db, permit)


def find_admit_request(db, request):
    row = db.execute('SELECT permit FROM admit_requests WHERE request = ?', (request,)).fetchone()
    if row is None:
        raise Problem(404, 'request_not_found')
    return find_entry_receipt(db, row['permit'])
