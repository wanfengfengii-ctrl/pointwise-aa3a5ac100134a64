import copy
import unittest

from finish_fixture import make_game


class FinishCase(unittest.TestCase):
    def setUp(self):
        self.game = self.enterContext(make_game())

    def response(self, reply, status=200):
        self.assertIsNotNone(reply, 'HTTP reply missing')
        actual, body = reply
        self.assertEqual(actual, status, body)
        return body

    def occurrence(self, player, team='home'):
        view = self.response(self.game.current(team))
        return next(member['occurrence'] for member in view['lineup']
                    if member['player'] == player)

    def leave(self, player, request, *, gate='A'):
        reply = self.game.leave(self.occurrence(player), request, gate=gate)
        return self.response(reply)['receipt']

    def assign(self, vacancy, player, gate, request):
        result = self.response(self.game.assign(vacancy, player, gate, request))
        self.assertEqual(result['status'], 'assigned')
        return result['permit']['permit']


class FinishTests(FinishCase):
    def finish_request(self, request='final-17'):
        return self.response(self.game.finish(request))

    def test_finish_pending_then_book_with_cutoff_admissions(self):
        game = self.game
        opened = self.response(game.open())
        old_book = self.response(game.book('before-shift'))
        h1, h2 = (member['occurrence'] for member in opened['lineups']['home'][:2])
        vacancy_a = self.response(game.leave(h1, 'leave-a', gate='A'))['receipt']['vacancy']
        vacancy_b = self.response(game.leave(h2, 'leave-b', gate='B'))['receipt']['vacancy']
        a, b = game.controls['A'], game.controls['B']
        permit_a = self.assign(vacancy_a, 'X', 'A', 'a')
        b.hold_delivery(vacancy_b)
        held_assign = self.response(game.assign(vacancy_b, 'Y', 'B', 'b'))
        self.assertEqual(held_assign, {'status': 'pending', 'vacancy': vacancy_b})
        a.drop('after', '/admit', times=1, permit=permit_a)
        a.drop('after', '/internal/outcome', permit=permit_a)
        self.assertIsNone(game.admit('A', permit_a, 'scan-a'))

        # gate B is unreachable: the referee gets pending, gate A already stopped
        b.lose_internal('before')
        pending = self.finish_request()
        self.assertEqual(pending, {'status': 'pending', 'match': 'M17', 'pending_gates': ['B']})

        # once accepted, new leaves, assignments and moves are refused
        h3 = self.occurrence('H3')
        self.assertEqual(self.response(game.leave(h3, 'late-leave'), 409)['error'], 'match_finishing')
        self.assertEqual(self.response(game.assign(vacancy_b, 'Z', 'A', 'late-assign'), 409)['error'],
                         'match_finishing')
        self.assertEqual(self.response(game.move(permit_a, 'B', 'late-move'), 409)['error'],
                         'match_finishing')

        # idempotent re-post and lookup continue the same finish
        self.assertEqual(self.response(game.finish('final-17')), pending)
        self.assertEqual(self.response(game.lookup('final-17')), pending)

        # request number conflicts
        self.assertEqual(self.response(game.finish('other-final'), 409)['error'], 'finish_conflict')
        occupied = self.response(game.send('/finish', {'match': 'M17', 'request': 'before-shift'}), 409)
        self.assertEqual(occupied['error'], 'finish_conflict')
        self.assertEqual(self.response(
            game.send('/finish', {'match': 'M18', 'request': 'final-17'}), 409)['error'],
            'finish_conflict')
        self.assertEqual(self.response(
            game.send('/finish', {'match': 'M99', 'request': 'ghost'}), 404)['error'],
            'match_not_found')

        # restore B and drive its stop; the held delivery arrives after the cutoff
        b.lose_internal('before', enabled=False)
        self.assertEqual(self.finish_request()['status'], 'pending')
        permit_b, delivered = b.release_delivery(game, 'B', vacancy_b)
        self.response(delivered)
        late = game.admit('B', permit_b, 'scan-b')
        self.assertEqual(late[0], 409)
        self.assertEqual(late[1]['error'], 'permit_stopped')

        # recover the dropped outcome at gate A, then both gates reconcile fully
        original = self.response(game.lookup('scan-a', gate='A'))['receipt']
        a.clear()
        finished = self.finish_request()
        self.assertEqual(finished['status'], 'finished')
        self.assertEqual(finished['book'], 'B:final-17')
        self.assertEqual(finished['pending'], [])
        self.assertEqual([m['player'] for m in finished['teams']['home']['lineup']],
                         ['H3', 'H4', 'H5', 'X'])
        self.assertEqual(finished['teams']['home']['substitutions'], 1)
        self.assertEqual(finished['teams']['away']['substitutions'], 0)
        self.assertEqual(finished['open_vacancies'], [vacancy_b])
        entries = [action for action in finished['actions'] if action['kind'] == 'entry']
        self.assertEqual(entries, [original])
        self.assertEqual(entries[0]['source'], 'gate:A')

        # completion receipts are repeatable and the book number reads the same book
        self.assertEqual(self.response(game.finish('final-17')), finished)
        self.assertEqual(self.response(game.lookup('final-17')), finished)
        self.assertEqual(self.response(game.send('/book', book=finished['book'])), finished)
        self.assertEqual(self.response(game.send('/book', book=old_book['book'])), old_book)
        again = self.response(game.lookup('scan-a', gate='A'))
        self.assertEqual(again['receipt'], original)

    def test_unissued_move_and_first_use_around_gate_cutoff(self):
        game = self.game
        self.response(game.open())
        vacancy = self.leave('H1', 'l1')['vacancy']
        permit = self.assign(vacancy, 'X', 'A', 'd1')

        # an old move whose receiver permit has not been issued yet
        game.controls['A'].drop('before', '/internal/settle', times=1, permit=permit)
        self.assertEqual(self.response(game.move(permit, 'B', 'm1')),
                         {'status': 'pending', 'vacancy': vacancy})

        # a second permit, already stored at gate B and still unused before cutoff
        other_vacancy = self.leave('H2', 'l2', gate='B')['vacancy']
        other = self.assign(other_vacancy, 'Y', 'B', 'd2')

        # stop gate A directly while desk messages to it fail; pre-stop admit at B works
        game.controls['A'].lose_internal('before')
        before = self.response(game.admit('B', other, 'pre-close'))
        self.assertEqual(before['receipt']['player'], 'Y')

        pending = self.finish_request('final-x')
        self.assertEqual(pending, {'status': 'pending', 'match': 'M17', 'pending_gates': ['A']})

        # while the old move has no settlement conclusion it stays pending and never
        # produces a receiver permit; once the conclusion arrives, issuing it is refused
        self.assertEqual(self.response(game.lookup('m1')),
                         {'status': 'pending', 'vacancy': vacancy})
        game.controls['A'].lose_internal('before', enabled=False)
        self.assertEqual(self.response(game.lookup('m1'), 409)['error'], 'match_finishing')
        receiver = game.send('/internal/outcome', gate='B', permit='P:m1')
        self.assertEqual(receiver, (200, {'state': 'unknown'}))
        finished = self.finish_request('final-x')
        self.assertEqual(finished['status'], 'finished')
        self.assertEqual(self.response(game.lookup('m1'), 409)['error'], 'match_finishing')

        # unused original permit cannot first-admit after the cutoff, used one stays re-claimable
        self.assertEqual(self.response(game.admit('A', permit, 'late-a'), 409)['error'],
                         'permit_stopped')
        self.assertEqual(self.response(game.admit('B', other, 'pre-close')), before)
        self.assertEqual([m['player'] for m in finished['teams']['home']['lineup']],
                         ['H3', 'H4', 'H5', 'Y'])
        self.assertEqual(finished['teams']['home']['substitutions'], 1)
        self.assertEqual(finished['open_vacancies'], [vacancy])
        entries = [action for action in finished['actions'] if action['kind'] == 'entry']
        self.assertEqual([entry['player'] for entry in entries], ['Y'])

    def test_receiver_permit_delivered_after_cutoff_never_first_admits(self):
        game = self.game
        self.response(game.open())
        vacancy = self.leave('H1', 'l1')['vacancy']
        permit = self.assign(vacancy, 'X', 'A', 'd1')
        # the move creates a receiver permit for B, but its delivery is held
        game.controls['B'].hold_delivery(vacancy)
        self.assertEqual(self.response(game.move(permit, 'B', 'm1')),
                         {'status': 'pending', 'vacancy': vacancy})
        finished = self.finish_request('f-cutoff')
        self.assertEqual(finished['status'], 'finished')
        self.assertEqual(finished['open_vacancies'], [vacancy])

        # the receiver permit only reaches B after B's stop cutoff
        receiver, delivery = game.controls['B'].release_delivery(game, 'B', vacancy)
        self.assertEqual(self.response(delivery)['state'], 'stopped')
        self.assertEqual(self.response(game.lookup('m1')),
                         {'status': 'pending', 'vacancy': vacancy})
        self.assertEqual(self.response(game.move(permit, 'B', 'm1')),
                         {'status': 'pending', 'vacancy': vacancy})
        self.assertEqual(self.response(game.admit('B', receiver, 'late-b'), 409)['error'],
                         'permit_stopped')
        reclaimed = self.response(game.finish('f-cutoff'))
        self.assertEqual(reclaimed, finished)
        self.assertEqual(reclaimed['open_vacancies'], [vacancy])

    def test_acknowledged_stop_survives_restart_while_reconciliation_pending(self):
        game = self.game
        self.response(game.open())
        vacancy = self.leave('H1', 'l1')['vacancy']
        permit = self.assign(vacancy, 'X', 'A', 'd1')
        self.response(game.admit('A', permit, 'a1'))
        # gate A stop is acknowledged but its permit outcome cannot be read yet
        game.controls['A'].drop('after', '/internal/outcome', permit=permit)
        game.controls['B'].lose_internal('before')
        self.assertEqual(self.finish_request('f-mid')['pending_gates'], ['B'])
        game.controls['B'].lose_internal('before', enabled=False)
        waiting = {'status': 'pending', 'match': 'M17', 'pending_gates': ['A']}
        self.assertEqual(self.finish_request('f-mid'), waiting)

        # restart keeps the acknowledged stop and the pending reconciliation
        game.reopen()
        self.assertEqual(self.response(game.finish('f-mid')), waiting)

        # once the gate outcome is reachable, the real entry reconciles into the book
        game.controls['A'].clear()
        finished = self.response(game.finish('f-mid'))
        self.assertEqual(finished['status'], 'finished')
        entries = [a for a in finished['actions'] if a['kind'] == 'entry']
        self.assertEqual([a['player'] for a in entries], ['X'])
        self.assertEqual(finished['open_vacancies'], [])

    def test_finish_survives_restart_and_other_matches_continue(self):
        game = self.game
        self.response(game.open())
        vacancy = self.leave('H1', 'l1')['vacancy']
        permit = self.assign(vacancy, 'X', 'A', 'd1')
        gate = game.controls['A']
        # lose the successful admission reply after the gate has stopped
        gate.drop('after', '/admit', times=1, permit=permit)
        gate.drop('after', '/internal/outcome', permit=permit)
        self.assertIsNone(game.admit('A', permit, 'scan-a'))
        pending = self.finish_request('final-restart')
        self.assertEqual(pending['pending_gates'], ['A'])

        # restart all three services on the same databases
        game.reopen()
        self.assertEqual(self.response(game.finish('final-restart')), pending)
        self.response(game.lookup('scan-a', gate='A'))
        game.controls['A'].clear()
        finished = self.response(game.finish('final-restart'))
        self.assertEqual(finished['status'], 'finished')

        # repeatable across another restart, same book and original gate receipt
        game.reopen()
        self.assertEqual(self.response(game.finish('final-restart')), finished)
        self.assertEqual(self.response(game.lookup('final-restart')), finished)
        self.assertEqual(self.response(game.send('/book', book=finished['book'])), finished)
        receipt = self.response(game.lookup('scan-a', gate='A'))['receipt']
        self.assertEqual((receipt['player'], receipt['gate'], receipt['vacancy']),
                         ('X', 'A', vacancy))

        # ordinary books remain retrievable with their original numbers
        ordinary = self.response(game.book('ordinary-1'))
        self.assertEqual(ordinary['status'], 'sealed')
        self.assertEqual(self.response(game.send('/book', book=ordinary['book'])), ordinary)

        # a different match still runs through the same gates without interference
        opening = copy.deepcopy(game.sample['opening'])
        opening['match'] = 'M18'
        self.response(game.open(opening))
        m18_view = self.response(game.send('/current', match='M18', team='home'))
        m18_occurrence = next(member['occurrence'] for member in m18_view['lineup']
                              if member['player'] == 'H1')
        other_vacancy = self.response(
            game.send('/leave', {'match': 'M18', 'occurrence': m18_occurrence,
                                 'request': 'm18-leave'}, gate='B'))['receipt']['vacancy']
        other_permit = self.response(
            game.assign(other_vacancy, 'Y', 'B', 'm18-assign'))['permit']['permit']
        other_entry = self.response(game.admit('B', other_permit, 'm18-admit'))['receipt']
        self.assertEqual(other_entry['match'], 'M18')
        other_book = self.response(game.send('/book', {'match': 'M18', 'request': 'm18-book'}))
        self.assertEqual(other_book['status'], 'sealed')
        self.assertEqual(other_book['teams']['home']['substitutions'], 1)


if __name__ == '__main__':
    unittest.main()
