from wire import Problem


def create_vacancy(db, receipt):
    db.execute(
        'INSERT INTO vacancies(vacancy, departure, match, team) VALUES (?, ?, ?, ?)',
        (receipt['vacancy'], receipt['id'], receipt['match'], receipt['team']),
    )


def get_vacancy(db, vacancy):
    row = db.execute('SELECT * FROM vacancies WHERE vacancy = ?', (vacancy,)).fetchone()
    if row is None:
        raise Problem(404, 'vacancy_not_found')
    return dict(row)


def reserve_vacancy(db, vacancy, permit, *, previous=None):
    updated = db.execute(
        'UPDATE vacancies SET active_permit = ? WHERE vacancy = ? '
        'AND receipt IS NULL AND active_permit IS ?',
        (permit, vacancy, previous),
    )
    if updated.rowcount != 1:
        raise Problem(409, 'vacancy_unavailable')


def consume_vacancy(db, vacancy, permit, receipt):
    updated = db.execute(
        'UPDATE vacancies SET receipt = ? WHERE vacancy = ? '
        'AND active_permit = ? AND receipt IS NULL',
        (receipt, vacancy, permit),
    )
    return updated.rowcount == 1
