import time

from entry.permits import get_permit, save_permit_state
from entry.receipts import bind_admit_request, find_entry_receipt, save_entry_receipt
from entry.storage import gate_transaction
from wire import Problem


def admit_player(db, station, gate, permit, request, *, clock=time.time_ns):
    if station != gate:
        raise Problem(409, 'wrong_gate')
    with gate_transaction(db):
        bind_admit_request(db, request, permit)
        original = get_permit(db, permit)
        if original is None:
            raise Problem(404, 'permit_not_found')
        if original['state'] == 'stopped':
            raise Problem(409, 'permit_stopped')
        if original['state'] == 'used':
            receipt = find_entry_receipt(db, permit)
            if receipt is None:
                raise RuntimeError('used permit has no original receipt')
            return receipt
        receipt = save_entry_receipt(db, permit, clock())
        save_permit_state(db, permit, 'used')
        return receipt
