from entry.permits import binding_of, get_permit, save_permit_state
from entry.receipts import find_entry_receipt
from entry.storage import gate_transaction


def _outcome(db, permit):
    if permit is None:
        return {'state': 'unknown'}
    result = {'state': permit['state'], 'permit': binding_of(permit)}
    if permit['state'] == 'used':
        result['receipt'] = find_entry_receipt(db, permit['permit'])
        if result['receipt'] is None:
            raise RuntimeError('used permit has no original receipt')
    return result


def read_permit_outcome(db, permit):
    with gate_transaction(db, write=False):
        return _outcome(db, get_permit(db, permit))


def settle_permit(db, permit):
    with gate_transaction(db):
        original = get_permit(db, permit)
        if original is not None and original['state'] == 'active':
            save_permit_state(db, permit, 'stopped')
            original = get_permit(db, permit)
        return _outcome(db, original)
