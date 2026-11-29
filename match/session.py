import json

from match.lifecycle import check_open_request
from match.lineup import starter_occurrences, validate_starters
from match.roster import normalize_rosters
from match.storage import match_transaction
from wire import Problem, encode, text


def _stored_match(db, match):
    row = db.execute('SELECT stage, parameters FROM matches WHERE match = ?', (match,)).fetchone()
    if row is None:
        return None
    return {'stage': row['stage'], 'parameters': json.loads(row['parameters'])}


def read_match(db, match):
    stored = _stored_match(db, match)
    if stored is None:
        raise Problem(404, 'match_not_found')
    parameters = stored['parameters']
    return {
        'match': match,
        'stage': stored['stage'],
        'rosters': parameters['rosters'],
        'starters': parameters['starters'],
        'lineups': starter_occurrences(match, parameters['starters']),
    }


def open_match(db, match, rosters, starters):
    text(match)
    rosters = normalize_rosters(rosters)
    parameters = {'rosters': rosters, 'starters': validate_starters(rosters, starters)}
    with match_transaction(db):
        if not check_open_request(_stored_match(db, match), parameters):
            db.execute('INSERT INTO matches VALUES (?, ?, ?)', (match, encode(parameters), 'playing'))
        return read_match(db, match)
