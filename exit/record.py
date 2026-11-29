import time

from dispatch.requests import bind_request, read_request, save_request_outcome
from dispatch.status import list_confirmed_entries, load_permit, refresh_assignment
from exit.eligibility import require_current_occurrence
from exit.receipts import find_leave_receipt, list_leave_receipts, save_leave_receipt
from exit.vacancies import create_vacancy
from match.lifecycle import require_open_match, require_playing
from match.session import read_match
from match.storage import match_transaction


def record_leave(db, link, match, occurrence, request, *, gate=None, clock=time.time_ns):
    parameters = {'match': match, 'occurrence': occurrence}
    if read_request(db, request) is None and occurrence.startswith('entry:'):
        permit = load_permit(db, occurrence.removeprefix('entry:'))
        if permit is not None and permit['match'] == match:
            refresh_assignment(db, link, permit['permit'])
    with match_transaction(db):
        previous = bind_request(db, request, 'leave', parameters)
        if previous is not None:
            return {'status': 'left', 'receipt': find_leave_receipt(db, request)}
        session = read_match(db, match)
        require_playing(session)
        require_open_match(db, match)
        actions = list_leave_receipts(db, match) + list_confirmed_entries(db, match)
        team, player = require_current_occurrence(session, actions, occurrence)
        receipt = save_leave_receipt(db, request, match, team, player, occurrence, gate, clock())
        create_vacancy(db, receipt)
        outcome = {'status': 'left', 'receipt': receipt}
        save_request_outcome(db, request, outcome)
        return outcome
