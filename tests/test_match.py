from copy import deepcopy

from tests.support import HttpCase


class MatchTests(HttpCase):
    def test_valid_open_and_empty_replay(self):
        opened = self.response(self.game.open())
        self.assertEqual((opened['match'], opened['stage']), ('M17', 'playing'))
        for team, players in [('home', ['H1', 'H2', 'H3', 'H4', 'H5']),
                              ('away', ['G1', 'G2', 'G3', 'G4', 'G5'])]:
            view = self.response(self.game.current(team))
            self.assertEqual(self.players(view), players)
            self.assertEqual(view['lineup'], opened['lineups'][team])
            self.assertEqual((view['substitutions'], view['pending']), (0, []))
        reordered = deepcopy(self.game.sample['opening'])
        reordered['rosters']['home'].reverse()
        self.assertEqual(self.response(self.game.open(reordered)), opened)
        reordered['starters']['home'].reverse()
        self.assertEqual(self.response(self.game.open(reordered), 409)['error'], 'opening_conflict')
        self.assertEqual(self.response(self.game.open()), opened)

    def test_duplicate_starter_rejects_both_teams(self):
        opening = deepcopy(self.game.sample['opening'])
        opening['starters']['home'][-1] = 'H1'
        self.assertEqual(self.response(self.game.open(opening), 400)['error'], 'duplicate_starter')
        for team in ('home', 'away'):
            self.assertEqual(self.response(self.game.current(team), 404)['error'], 'match_not_found')
        self.assertEqual(self.response(self.game.open())['match'], 'M17')

    def test_reopen_preserves_activity(self):
        opened = self.response(self.game.open())
        departure = self.leave('H1', 'l1')
        permit = self.assign(departure['vacancy'], 'X', 'A', 'd1')
        admission = self.response(self.game.admit('A', permit, 'a1'))
        before = self.response(self.game.current())
        self.assertEqual((self.players(before), before['substitutions']), (['H2', 'H3', 'H4', 'H5', 'X'], 1))
        self.game.reopen()
        self.assertEqual(self.response(self.game.open()), opened)
        self.assertEqual(self.response(self.game.current()), before)
        self.assertEqual(self.response(self.game.lookup('d1')), admission)
        self.assertEqual(self.response(self.game.leave(departure['occurrence'], 'l1'))['receipt'], departure)

    def test_a_different_match_cannot_use_an_occurrence(self):
        self.response(self.game.open())
        occurrence = self.occurrence('H1')
        opening = dict(self.game.sample['opening'], match='M18')
        self.response(self.game.open(opening))
        body = {'match': 'M18', 'occurrence': occurrence, 'request': 'cross-match'}
        self.assertEqual(self.response(self.game.send('/leave', body, gate='B'), 409)['error'], 'occurrence_not_current')
        self.assertEqual(len(self.response(self.game.send('/current', match='M18', team='home'))['lineup']), 5)
