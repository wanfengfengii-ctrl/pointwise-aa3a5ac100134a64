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
