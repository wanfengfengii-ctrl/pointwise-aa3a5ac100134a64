from dispatch.requests import bind_request
from dispatch.status import delivery_status, list_confirmed_entries, register_permit, reserved_players
from exit.receipts import list_leave_receipts
from exit.vacancies import get_vacancy, reserve_vacancy
from handover.lineup import project_lineup
from match.lifecycle import require_open_match, require_playing
from match.roster import is_registered
from match.session import read_match
from match.storage import match_transaction
from wire import Problem


def require_eligible_substitute(db, session, team, player):
    match = session['match']
    if not is_registered(session['rosters'], team, player):
        raise Problem(409, 'unregistered_substitute')
    actions = list_leave_receipts(db, match) + list_confirmed_entries(db, match)
    present = {member['player'] for member in project_lineup(session, actions)['lineups'][team]}
    if player in present or player in reserved_players(db, match, team):
        raise Problem(409, 'substitute_unavailable')


def assign_gate(db, link, vacancy, player, gate, request):
    link.require_gate(gate)
    parameters = {'vacancy': vacancy, 'player': player, 'gate': gate}
    permit = f'P:{request}'
    with match_transaction(db):
        previous = bind_request(db, request, 'assign', parameters)
        if previous is None:
            slot = get_vacancy(db, vacancy)
            session = read_match(db, slot['match'])
            require_playing(session)
            require_open_match(db, slot['match'])
            if slot['active_permit'] is not None or slot['receipt'] is not None:
                raise Problem(409, 'vacancy_unavailable')
            require_eligible_substitute(db, session, slot['team'], player)
            register_permit(db, permit, slot, player, gate)
            reserve_vacancy(db, vacancy, permit)
    return delivery_status(db, link, request, permit, 'assigned')
