import json
import unittest

from tests.support import HttpCase


class HandoverTests(HttpCase):
    def test_full_shift(self):
        game = self.game
        steps = game.sample['steps']
        opened = self.response(game.open())
        self.assertEqual(len(opened['lineups']['home']), 5)
        departure = self.leave(**steps['first_leave'])
        vacancy = departure['vacancy']
        permit = self.assign(vacancy, **steps['first_assign'])
        gate = game.controls['A']
        gate.drop('after', '/admit', times=1, permit=permit)
        gate.drop('after', '/internal/outcome', permit=permit)
        gate.drop('after', '/internal/settle', permit=permit)
        self.assertIsNone(game.admit(permit=permit, **steps['first_admit']))
        moved = self.response(game.move(permit, **steps['move']))
        self.assertEqual(moved, {'status': 'pending', 'vacancy': vacancy})
        other = self.leave(**steps['other_leave'])
        other_permit = self.assign(other['vacancy'], **steps['other_assign'])
        other_entry = self.response(game.admit(permit=other_permit, **steps['other_admit']))['receipt']
        pending_view = self.response(game.current())
        self.assertEqual((self.players(pending_view), pending_view['substitutions']), (['H3', 'H4', 'H5', 'Y'], 1))
        blocked = self.response(game.book(**steps['book']))
        self.assertEqual(blocked['status'], 'pending')
        self.assertNotIn('book', blocked)
        self.assertEqual([issue['vacancy'] for issue in blocked['pending']], [vacancy])
        self.assertEqual(blocked['pending'][0]['sources'], [{'gate': 'A', 'permit': permit, 'reason': 'unconfirmed_outcome'}])
        gate.clear()
        original = self.response(game.lookup(steps['move']['request']))
        self.assertEqual((original['status'], original['receipt']['gate'], original['receipt']['player']), ('admitted', 'A', 'X'))
        next_vacancy = self.leave(**steps['return_leave'])['vacancy']
        self.assertNotIn(next_vacancy, (vacancy, other['vacancy']))
        self.assertEqual(self.response(game.admit(permit=permit, **steps['first_admit'])), original)
        final_view = self.response(game.current())
        actual = {'players': self.players(final_view), 'substitutions': final_view['substitutions'], 'pending': final_view['pending']}
        expected = {'players': ['H3', 'H4', 'H5', 'Y'], 'substitutions': 2, 'pending': []}
        self.assertEqual(actual, expected)
        sealed = self.response(game.book(**steps['book']))
        self.assertEqual(sealed['status'], 'sealed')
        actual_order = [[entry['kind'], entry['player'], entry['gate'], entry['vacancy']] for entry in sealed['actions']]
        expected_order = [
            ['leave', 'H1', 'A', vacancy], ['entry', 'X', 'A', vacancy],
            ['leave', 'H2', 'B', other['vacancy']], ['entry', 'Y', 'B', other['vacancy']],
            ['leave', 'X', 'A', next_vacancy],
        ]
        self.assertEqual(actual_order, expected_order)
        self.assertEqual(sealed['actions'][1], original['receipt'])
        self.assertEqual(sealed['actions'][3], other_entry)
        self.assertEqual([entry['source'] for entry in sealed['actions']], ['desk', 'gate:A', 'desk', 'gate:B', 'desk'])
        self.assertEqual(sealed['open_vacancies'], [next_vacancy])
        self.assertEqual(sealed['teams']['home']['substitutions'], 2)
        self.assertEqual(sealed['teams']['away']['substitutions'], 0)
        game.reopen()
        self.assertEqual(self.response(game.open()), opened)
        self.assertEqual(self.response(game.lookup(steps['book']['request'])), sealed)
        self.assertEqual(self.response(game.book(**steps['book'])), sealed)
        next_permit = self.assign(next_vacancy, **steps['next_assign'])
        self.response(game.admit(permit=next_permit, **steps['next_admit']))
        after = self.response(game.current())
        away = self.response(game.current('away'))
        stored = self.response(game.send('/book', book=sealed['book']))
        self.assertEqual(stored, sealed)
        downstream_expected = {'order': expected_order, 'live_home': ['H3', 'H4', 'H5', 'Y', 'Z'],
                               'live_count': 3, 'book_count': 2, 'away_count': 0, 'away_players': ['G1', 'G2', 'G3', 'G4', 'G5']}
        downstream_actual = {
            'order': [[action['kind'], action['player'], action['gate'], action['vacancy']] for action in stored['actions']],
            'live_home': self.players(after), 'live_count': after['substitutions'],
            'book_count': stored['teams']['home']['substitutions'], 'away_count': away['substitutions'],
            'away_players': self.players(away),
        }
        self.assertEqual(downstream_actual, downstream_expected)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v8', 'input': game.sample, 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['entry/admit.py', 'dispatch/transfer.py', 'dispatch/status.py', 'exit/record.py',
                           'handover/lineup.py', 'handover/tally.py', 'handover/reconcile.py', 'handover/book.py'],
            'oracle': '按已知的五次实际进出手算行序和主队名单。原册两次实入，续办 Z 后实时三次，客队仍为原首发。',
        }, ensure_ascii=False), flush=True)

    def test_causal_order_survives_clock_skew(self):
        self.response(self.game.open())
        departure = self.leave('H1', 'l1')
        permit = self.assign(departure['vacancy'], 'X', 'A', 'd1')
        self.game.clock.set(-20)
        admission = self.response(self.game.admit('A', permit, 'a1'))['receipt']
        self.game.clock.set(-40)
        last = self.response(self.game.leave(admission['occurrence'], 'l2', gate='B'))['receipt']
        self.assertGreater(departure['recorded_ns'], admission['recorded_ns'])
        self.assertGreater(admission['recorded_ns'], last['recorded_ns'])
        book = self.response(self.game.book('causal'))
        self.assertEqual(book['actions'], [departure, admission, last])
        self.assertEqual(book['open_vacancies'], [last['vacancy']])
        self.assertEqual(book['teams']['home']['substitutions'], 1)


if __name__ == '__main__':
    unittest.main(defaultTest='HandoverTests.test_full_shift')
