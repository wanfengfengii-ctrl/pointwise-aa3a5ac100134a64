from collections import defaultdict
from heapq import heappop, heappush

from match.lineup import starter_occurrences


def _order_key(action):
    return action['recorded_ns'], action['source'], action['sequence'], action['id']


def order_actual_actions(actions):
    by_id = {action['id']: action for action in actions}
    departures = {action['vacancy']: action['id'] for action in actions if action['kind'] == 'leave'}
    arrivals = {action['occurrence']: action['id'] for action in actions if action['kind'] == 'entry'}
    by_source = defaultdict(list)
    for action in actions:
        by_source[action['source']].append(action)

    followers = {number: set() for number in by_id}
    prerequisites = dict.fromkeys(by_id, 0)

    def precedes(first, second):
        if first is not None and second not in followers[first]:
            followers[first].add(second)
            prerequisites[second] += 1

    for source_actions in by_source.values():
        source_actions.sort(key=lambda action: (action['sequence'], action['id']))
        for earlier, later in zip(source_actions, source_actions[1:]):
            precedes(earlier['id'], later['id'])
    for action in actions:
        if action['kind'] == 'entry':
            precedes(departures.get(action['vacancy']), action['id'])
        else:
            precedes(arrivals.get(action['occurrence']), action['id'])

    ready = []
    for number, count in prerequisites.items():
        if count == 0:
            heappush(ready, _order_key(by_id[number]))
    ordered = []
    while ready:
        *_, number = heappop(ready)
        ordered.append(by_id[number])
        for later in followers[number]:
            prerequisites[later] -= 1
            if prerequisites[later] == 0:
                heappush(ready, _order_key(by_id[later]))
    blocked = sorted((by_id[number] for number, count in prerequisites.items() if count), key=_order_key)
    return ordered, blocked


def _issue(action, reason):
    return {key: action.get(key) for key in ('vacancy', 'team', 'gate', 'permit', 'source', 'id')} | {'reason': reason}


def project_lineup(match, actions):
    starters = starter_occurrences(match['match'], match['starters'])
    present = {
        team: {member['player']: member['occurrence'] for member in lineup}
        for team, lineup in starters.items()
    }
    ordered, blocked = order_actual_actions(actions)
    issues = [_issue(action, 'causal_order_conflict') for action in blocked]
    vacancies = {}
    accepted = []
    for action in ordered:
        team, player = action['team'], action['player']
        occurrence, vacancy = action['occurrence'], action['vacancy']
        if action['match'] != match['match'] or team not in present:
            issues.append(_issue(action, 'action_outside_match'))
            continue
        lineup = present[team]
        if action['kind'] == 'leave':
            if lineup.get(player) != occurrence or vacancy in vacancies:
                issues.append(_issue(action, 'departure_occurrence_conflict'))
                continue
            del lineup[player]
            vacancies[vacancy] = team
        else:
            if vacancies.get(vacancy) != team or player in lineup or player not in match['rosters'][team]:
                issues.append(_issue(action, 'entry_vacancy_or_player_conflict'))
                continue
            del vacancies[vacancy]
            lineup[player] = occurrence
        accepted.append(action)
    return {
        'lineups': {team: [{'player': player, 'occurrence': lineup[player]} for player in sorted(lineup)]
                    for team, lineup in present.items()},
        'actions': accepted,
        'issues': issues,
        'open_vacancies': sorted(vacancies),
    }
