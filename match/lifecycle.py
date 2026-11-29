from wire import Problem


def check_open_request(existing, parameters):
    if existing is None:
        return False
    if existing['parameters'] != parameters:
        raise Problem(409, 'opening_conflict')
    return True


def require_playing(match):
    if match['stage'] != 'playing':
        raise Problem(409, 'match_not_playing')


def require_open_match(db, match):
    """Reject writes once a referee finish for the match has been accepted."""
    row = db.execute('SELECT 1 FROM finishes WHERE match = ?', (match,)).fetchone()
    if row is not None:
        raise Problem(409, 'match_finishing')
