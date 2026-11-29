from wire import Problem, fields, text

TEAMS = ('home', 'away')


def normalize_rosters(rosters):
    fields(rosters, *TEAMS)
    normalized = {}
    for team in TEAMS:
        players = rosters[team]
        if not isinstance(players, list):
            raise Problem(400, 'invalid_roster')
        names = sorted(map(text, players))
        if len(set(names)) != len(names):
            raise Problem(400, 'duplicate_roster_player')
        normalized[team] = names
    return normalized


def is_registered(rosters, team, player):
    return player in rosters.get(team, ())
