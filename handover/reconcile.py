from dispatch.status import list_confirmed_entries, pending_vacancies, refresh_match
from exit.receipts import list_leave_receipts
from handover.lineup import project_lineup
from handover.tally import count_substitutions
from match.roster import TEAMS
from match.session import read_match
from match.storage import match_transaction
from wire import Problem


def inspect_match(db, match):
    session = read_match(db, match)
    facts = list_leave_receipts(db, match) + list_confirmed_entries(db, match)
    view = project_lineup(session, facts)
    counts = count_substitutions(match, TEAMS, view['actions'])
    pending = {}
    for issue in pending_vacancies(db, match) + view['issues']:
        key = issue['team'], issue['vacancy']
        item = pending.setdefault(key, {'team': key[0], 'vacancy': key[1], 'sources': []})
        item['sources'].append({name: value for name, value in issue.items() if name not in ('team', 'vacancy')})
    return {
        'match': match,
        'teams': {team: {'lineup': view['lineups'][team], 'substitutions': counts[team]} for team in TEAMS},
        'pending': [pending[key] for key in sorted(pending)],
        'actions': view['actions'],
        'open_vacancies': view['open_vacancies'],
    }


def read_current(db, link, match, team):
    if team not in TEAMS:
        raise Problem(400, 'invalid_team')
    refresh_match(db, link, match)
    with match_transaction(db, write=False):
        view = inspect_match(db, match)
        return dict(view['teams'][team], match=match, team=team,
                    pending=[item for item in view['pending'] if item['team'] == team])
