from tests.support import HttpCase


class TransferTests(HttpCase):
    def test_lost_entry_only_target_vacancy_pending(self):
        self.response(self.game.open())
        vacancy = self.leave('H1', 'l1')['vacancy']
        permit = self.assign(vacancy, 'X', 'A', 'd1')
        gate = self.game.controls['A']
        gate.drop('after', '/admit', times=1, permit=permit)
        gate.drop('after', '/internal/settle', permit=permit)
        gate.drop('after', '/internal/outcome', permit=permit)
        self.assertIsNone(self.game.admit('A', permit, 'a1'))
        original = self.response(self.game.lookup('a1', gate='A'))
        self.assertEqual(original['receipt']['player'], 'X')
        pending = {'status': 'pending', 'vacancy': vacancy}
        self.assertEqual(self.response(self.game.move(permit, 'B', 'm1')), pending)
        self.assertEqual(self.response(self.game.lookup('m1')), pending)
        self.assertEqual(self.response(self.game.admit('B', permit, 'wrong-permit'), 404)['error'], 'permit_not_found')
        other = self.leave('H2', 'l2', gate='B')['vacancy']
        other_permit = self.assign(other, 'Y', 'B', 'd2')
        self.response(self.game.admit('B', other_permit, 'a2'))
        view = self.response(self.game.current())
        self.assertEqual((self.players(view), view['substitutions']), (['H3', 'H4', 'H5', 'Y'], 1))
        self.assertEqual([item['vacancy'] for item in view['pending']], [vacancy])
        gate.clear()
        self.assertEqual(self.response(self.game.lookup('m1')), original)
        self.assertEqual(self.response(self.game.lookup('d1')), original)
        self.assertEqual(self.response(self.game.current())['substitutions'], 2)

    def test_original_can_admit_while_move_has_no_conclusion(self):
        self.response(self.game.open())
        vacancy = self.leave('H1', 'l1')['vacancy']
        permit = self.assign(vacancy, 'X', 'A', 'd1')
        self.game.controls['A'].drop('before', '/internal/settle', times=1, permit=permit)
        first = self.response(self.game.move(permit, 'B', 'm1'))
        self.assertEqual(first, {'status': 'pending', 'vacancy': vacancy})
        actual = self.response(self.game.admit('A', permit, 'late-a'))
        self.assertEqual(self.response(self.game.lookup('m1')), actual)
        self.assertEqual(self.response(self.game.current())['substitutions'], 1)

    def test_settlement_reply_lost_and_unused_return_survives_reopen(self):
        self.response(self.game.open())
        vacancy = self.leave('H1', 'l1')['vacancy']
        permit = self.assign(vacancy, 'X', 'A', 'd1')
        self.game.controls['A'].drop('before', '/admit', times=1, permit=permit)
        self.assertIsNone(self.game.admit('A', permit, 'late-a'))
        self.game.controls['A'].drop('after', '/internal/settle', times=1, permit=permit)
        self.assertEqual(self.response(self.game.move(permit, 'B', 'm1')), {'status': 'pending', 'vacancy': vacancy})
        stopped = self.response(self.game.send('/internal/outcome', gate='A', permit=permit))
        self.assertEqual(stopped['state'], 'stopped')
        self.game.reopen()
        self.assertEqual(self.response(self.game.move(permit, 'A', 'm1'), 409)['error'], 'request_conflict')
        self.game.controls['B'].drop('after', '/internal/permit', times=1, vacancy=vacancy)
        self.assertEqual(self.response(self.game.lookup('m1')), {'status': 'pending', 'vacancy': vacancy})
        self.game.reopen()
        moved = self.response(self.game.move(permit, 'B', 'm1'))
        self.assertEqual(moved['status'], 'moved')
        receiver = moved['permit']
        self.assertEqual((receiver['vacancy'], receiver['player'], receiver['gate']), (vacancy, 'X', 'B'))
        self.assertNotEqual(receiver['permit'], permit)
        self.assertEqual(self.response(self.game.lookup('m1')), moved)
        original_assignment = self.response(self.game.assign(vacancy, 'X', 'A', 'd1'))['permit']
        repeated = self.response(self.game.send('/internal/permit', original_assignment, gate='A'))
        self.assertEqual(repeated, stopped)
        admission = self.response(self.game.admit('B', receiver['permit'], 'a2'))
        self.assertEqual(self.response(self.game.admit('B', receiver['permit'], 'a2')), admission)
        self.assertEqual(self.response(self.game.admit('A', permit, 'late-a'), 409)['error'], 'permit_stopped')
        self.assertEqual(self.response(self.game.lookup('late-a', gate='A'), 404)['error'], 'request_not_found')
        self.assertEqual(self.response(self.game.current())['substitutions'], 1)
        self.assertEqual(self.response(self.game.book('b1'))['actions'][-1], admission['receipt'])

    def test_receipt_uses_original_vacancy_and_rejects_changed_request(self):
        self.response(self.game.open())
        vacancy = self.leave('H1', 'l1')['vacancy']
        permit = self.assign(vacancy, 'X', 'A', 'd1')
        original = self.response(self.game.admit('A', permit, 'a1'))
        next_leave = self.response(self.game.leave(original['receipt']['occurrence'], 'l2', gate='B'))['receipt']
        new_vacancy = next_leave['vacancy']
        self.assertNotEqual(vacancy, new_vacancy)
        self.game.reopen()
        self.assertEqual(self.response(self.game.admit('A', permit, 'a1')), original)
        self.assertEqual(self.response(self.game.lookup('d1')), original)
        self.assertEqual(self.response(self.game.move(permit, 'B', 'old-move')), original)
        view = self.response(self.game.current())
        self.assertEqual((self.players(view), view['substitutions'], view['pending']), (['H2', 'H3', 'H4', 'H5'], 1, []))
        second = self.assign(new_vacancy, 'Z', 'A', 'd2')
        self.assertEqual(self.response(self.game.admit('A', second, 'a1'), 409)['error'], 'request_conflict')
        self.assertEqual(self.response(self.game.move(second, 'B', 'old-move'), 409)['error'], 'request_conflict')
        new_receipt = self.response(self.game.admit('A', second, 'a2'))['receipt']
        self.assertEqual((original['receipt']['vacancy'], new_receipt['vacancy']), (vacancy, new_vacancy))
        self.assertEqual(self.response(self.game.current())['substitutions'], 2)
