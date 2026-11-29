from tests.support import HttpCase


class SubstitutionTests(HttpCase):
    def test_count_after_physical_admit(self):
        self.response(self.game.open())
        departure = self.leave('H1', 'l1')
        vacancy = departure['vacancy']
        self.assertEqual(departure['gate'], 'A')
        view = self.response(self.game.current())
        self.assertEqual((len(view['lineup']), view['substitutions'], view['pending']), (4, 0, []))
        permit = self.assign(vacancy, 'X', 'A', 'd1')
        view = self.response(self.game.current())
        self.assertEqual((len(view['lineup']), view['substitutions']), (4, 0))
        self.assertEqual([item['vacancy'] for item in view['pending']], [vacancy])
        self.assertEqual(self.response(self.game.admit('B', permit, 'wrong', station='A'), 409)['error'], 'wrong_gate')
        admission = self.response(self.game.admit('A', permit, 'a1'))
        self.assertEqual(admission['receipt']['vacancy'], vacancy)
        self.assertEqual(self.response(self.game.admit('A', permit, 'a1')), admission)
        self.assertEqual(self.response(self.game.lookup('a1', gate='A')), admission)
        self.assertEqual(self.response(self.game.lookup('d1')), admission)
        view = self.response(self.game.current())
        self.assertEqual((self.players(view), view['substitutions'], view['pending']),
                         (['H2', 'H3', 'H4', 'H5', 'X'], 1, []))
        self.assertEqual(self.response(self.game.lookup('unknown'), 404)['error'], 'request_not_found')

    def test_candidate_reserved(self):
        self.response(self.game.open())
        first = self.leave('H1', 'l1')['vacancy']
        second = self.leave('H2', 'l2', gate='B')['vacancy']
        permit = self.assign(first, 'X', 'A', 'd1')
        rejected = self.response(self.game.assign(second, 'X', 'B', 'd2'), 409)
        self.assertEqual(rejected['error'], 'substitute_unavailable')
        other = self.assign(second, 'Y', 'B', 'd3')
        self.assertEqual(self.response(self.game.admit('A', permit, 'a1'))['receipt']['vacancy'], first)
        self.assertEqual(self.response(self.game.admit('B', other, 'a2'))['receipt']['vacancy'], second)
        self.assertEqual(self.response(self.game.current())['substitutions'], 2)

    def test_old_occurrence_rejected_after_return(self):
        self.response(self.game.open())
        old = self.occurrence('H1')
        first = self.response(self.game.leave(old, 'l1'))['receipt']
        second = self.leave('H2', 'l2')['vacancy']
        permit = self.assign(second, 'H1', 'B', 'd1')
        receipt = self.response(self.game.admit('B', permit, 'a1'))['receipt']
        self.assertNotEqual(receipt['occurrence'], old)
        before = self.response(self.game.current())
        self.assertEqual(self.response(self.game.leave(old, 'old'), 409)['error'], 'occurrence_not_current')
        self.assertEqual(self.response(self.game.lookup('old'), 404)['error'], 'request_not_found')
        self.assertEqual(self.response(self.game.current()), before)
        next_leave = self.response(self.game.leave(receipt['occurrence'], 'new', gate='B'))['receipt']
        self.assertNotIn(next_leave['vacancy'], [first['vacancy'], second])
        self.assertEqual(self.response(self.game.current())['substitutions'], 1)

    def test_permit_delivery_reply_lost(self):
        self.response(self.game.open())
        vacancy = self.leave('H1', 'l1')['vacancy']
        self.game.controls['A'].drop('after', '/internal/permit', times=1, vacancy=vacancy)
        pending = self.response(self.game.assign(vacancy, 'X', 'A', 'd1'))
        self.assertEqual(pending, {'status': 'pending', 'vacancy': vacancy})
        self.game.reopen()
        self.assertEqual(self.response(self.game.assign(vacancy, 'Y', 'A', 'd1'), 409)['error'], 'request_conflict')
        self.assertEqual(self.response(self.game.assign(vacancy, 'X', 'B', 'd2'), 409)['error'], 'vacancy_unavailable')
        issued = self.response(self.game.lookup('d1'))
        self.assertEqual(issued['status'], 'assigned')
        self.assertEqual(issued, self.response(self.game.assign(vacancy, 'X', 'A', 'd1')))
        admit = self.response(self.game.admit('A', issued['permit']['permit'], 'a1'))
        self.assertEqual(admit['receipt']['vacancy'], vacancy)
