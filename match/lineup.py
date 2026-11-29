from match.roster import TEAMS, is_registered
from wire import Problem, encode, fields, text


def validate_starters(rosters, starters):
    fields(starters, *TEAMS)
    normalized = {}
    for team in TEAMS:
        players = starters[team]
        if not isinstance(players, list) or len(players) != 5:
            raise Problem(400, 'invalid_starter_count')
        names = list(map(text, players))
        if len(set(names)) != 5:
            raise Problem(400, 'duplicate_starter')
        if any(not is_registered(rosters, team, player) for player in names):
            raise Problem(400, 'unregistered_starter')
        normalized[team] = names
    return normalized


def starter_occurrences(match, starters):
    return {
        team: [
            {'player': player, 'occurrence': 'start:' + encode([match, team, position])}
            for position, player in enumerate(players, 1)
        ]
        for team, players in starters.items()
    }
