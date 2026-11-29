"""Formal finish demonstration: referee flow from pending cutoff to the final book.

Runs three real loopback services in temporary directories and prints a compact
JSON report of the pending reply, the refused late admission and the finished
book. Run with: python3 -B finish_demo.py
"""
import json

from finish_fixture import make_game, ok


def run_demo():
    with make_game() as game:
        opened = ok(game.open())
        ordinary = ok(game.book('ordinary-book'))
        h1, h2 = (member['occurrence'] for member in opened['lineups']['home'][:2])
        vacancy_a = ok(game.leave(h1, 'leave-a', gate='A'))['receipt']['vacancy']
        vacancy_b = ok(game.leave(h2, 'leave-b', gate='B'))['receipt']['vacancy']
        gate_a, gate_b = game.controls['A'], game.controls['B']
        permit_a = ok(game.assign(vacancy_a, 'X', 'A', 'assign-a'))['permit']['permit']
        gate_b.hold_delivery(vacancy_b)
        ok(game.assign(vacancy_b, 'Y', 'B', 'assign-b'))
        gate_a.drop('after', '/admit', times=1, permit=permit_a)
        gate_a.drop('after', '/internal/outcome', permit=permit_a)
        assert game.admit('A', permit_a, 'scan-a') is None

        # gate B cannot answer: the referee finish is accepted but still pending
        gate_b.lose_internal('before')
        pending = ok(game.finish('final-17'))
        refused_new = game.leave(h2, 'after-finish-leave', gate='A')
        assert refused_new[0] == 409

        # gate B recovers and reaches its stop cutoff; the held permit then arrives late
        gate_b.lose_internal('before', enabled=False)
        ok(game.finish('final-17'))
        permit_b, delivery = gate_b.release_delivery(game, 'B', vacancy_b)
        ok(delivery)
        late_admit = game.admit('B', permit_b, 'scan-b')
        assert late_admit[0] == 409 and late_admit[1]['error'] == 'permit_stopped'

        # recover gate A's lost outcome, then both gates reconcile into the final book
        original = ok(game.lookup('scan-a', gate='A'))['receipt']
        gate_a.clear()
        finished = ok(game.finish('final-17'))
        reclaimed = ok(game.lookup('final-17'))
        assert reclaimed == finished
        stored = ok(game.send('/book', book=finished['book']))
        assert stored == finished
        old_book = ok(game.send('/book', book=ordinary['book']))
        assert old_book == ordinary

        return {
            'pending_reply': pending,
            'new_leave_after_finish': {'http_status': refused_new[0], 'error': refused_new[1]['error']},
            'late_first_admission': {'http_status': late_admit[0], 'error': late_admit[1]['error']},
            'finished_book': finished['book'],
            'home_lineup': [member['player'] for member in finished['teams']['home']['lineup']],
            'home_substitutions': finished['teams']['home']['substitutions'],
            'away_substitutions': finished['teams']['away']['substitutions'],
            'open_vacancies': finished['open_vacancies'],
            'entry_actions': [
                {'player': action['player'], 'gate': action['gate'], 'source': action['source'],
                 'permit': action['permit'], 'vacancy': action['vacancy']}
                for action in finished['actions'] if action['kind'] == 'entry'
            ],
            'gate_a_original_receipt': original['id'],
            'ordinary_book_reclaimed': old_book['book'],
        }


if __name__ == '__main__':
    print(json.dumps(run_demo(), ensure_ascii=False, sort_keys=True, indent=1))
