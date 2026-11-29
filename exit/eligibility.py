from handover.lineup import project_lineup
from wire import Problem


def require_current_occurrence(match, actions, occurrence):
    view = project_lineup(match, actions)
    for team, lineup in view['lineups'].items():
        for member in lineup:
            if occurrence == member['occurrence']:
                return team, member['player']
    raise Problem(409, 'occurrence_not_current')
