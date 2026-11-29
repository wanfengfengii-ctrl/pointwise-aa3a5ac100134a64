def count_substitutions(match, teams, actions):
    consumed = {team: set() for team in teams}
    for action in actions:
        if action['kind'] == 'entry' and action['match'] == match:
            consumed[action['team']].add(action['vacancy'])
    return {team: len(vacancies) for team, vacancies in consumed.items()}
