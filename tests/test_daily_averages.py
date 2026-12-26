"""12/27: 次の試合の選手平均が、使い回した名簿と一緒に古いまま残らないこと。"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import daily_lineups as d
import official_data as official
import preview_data as data
import refresh_next_preview as r

NOW = datetime(2026, 12, 27, 4, 0, tzinfo=data.JST)
STATS = 'https://www.bleague.jp/stats/x'


class Client:
    sources = [{'url': STATS, 'retrieved_at': '2026-12-26T19:00:00+00:00'}]

    def get(self, url):
        return ''


def game(start, n='1'):
    return {'game_id': n, 'competition': 'BP', 'season': '2026-27', 'home': 'H', 'away': 'A', 'home_id': 'h', 'away_id': 'a',
            'starts_at': start.isoformat(), 'source': 'game'+n}


def bundle(g, hours=9, average='29.3', games=24):
    n = g['game_id']
    return {'game': g, 'retrieved_at': (NOW - timedelta(hours=hours)).isoformat(),
            'players': [{'player_id': n+t, 'team_id': t, 'competition': 'BP', 'season': '2026-27', 'metric': 'EFF', 'aggregation': 'average',
                         'average': average, 'games': games, 'stats_source': STATS, 'coverage_complete': True} for t in 'ha']}


def official_list(average='29.4', games=25, skip=()):
    return {n+t: {'average': Decimal(average), 'games': games, 'stats_source': STATS} for n in '123' for t in 'ha' if n+t not in skip}


AHEAD = NOW + timedelta(hours=9)
DAY = '2026-12-27'


class Averages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.dir = self.root/'data/match_articles'; self.dir.mkdir(parents=True)

    def run_league(self, rows, averages, roster_error=None):
        """rows: (試合, 保存分 or None)。返り値は (平均の並び, 理由, 書いたファイル, 取りに行ったか)"""
        for g, b in rows:
            if b: (self.dir/f"players-{g['game_id']}.json").write_text(json.dumps(b))
        before = {p.name: p.read_text() for p in self.dir.iterdir()}
        made = []

        def new(client, g, date):
            if g['game_id'] == roster_error: raise ValueError('名簿')
            made.append(g['game_id'])
            b = bundle(g, 0)
            for p in b['players']:
                for k in ('metric', 'aggregation', 'average', 'games', 'stats_source', 'coverage_complete'): p.pop(k)
            return b
        effect = {'side_effect': averages} if isinstance(averages, Exception) else {'return_value': averages}
        self.made = made
        with mock.patch.object(official, 'fetch_averages', **effect) as f, mock.patch.object(d, 'new_bundle', new):
            try:
                bundles, at, error = d.league_bundles(Client(), self.root, [g for g, _ in rows], DAY, NOW)
                out = [str(b['players'][0]['average']) for b in bundles]
                self.assertEqual(at is None, bool(error) or not f.called)
            except ValueError as exc:
                out, error = None, str(exc)
        written = sorted(p.name[8:-5] for p in self.dir.iterdir() if before.get(p.name) != p.read_text())
        return out, error, written, f.called

    def test_before_tipoff_uses_new_average_and_saves(self):
        g = game(AHEAD)
        self.assertEqual(self.run_league([(g, bundle(g))], official_list()), (['29.4'], None, ['1'], True))
        self.assertEqual(self.made, [])      # 名簿は使い回す
        self.assertEqual(json.loads((self.dir/'players-1.json').read_text())['players'][0]['games'], 25)

    def test_same_values_do_not_rewrite(self):
        g = game(AHEAD)
        self.assertEqual(self.run_league([(g, bundle(g))], official_list('29.3', 24)), (['29.3'], None, [], True))

    def test_started_game_keeps_saved_even_after_36_hours(self):
        for hours in (9, 40):
            g = game(NOW - timedelta(hours=1))
            self.assertEqual(self.run_league([(g, bundle(g, hours))], official_list()), (['29.3'], None, [], False))

    def test_hole_or_failure_keeps_the_whole_league(self):
        for bad in (official_list(skip=('2h',)), official_list('29.0', 23), official.DataError('x')):
            rows = [(g, bundle(g)) for g in (game(AHEAD, '1'), game(AHEAD, '2'))]
            out, error, written, _ = self.run_league(rows, bad)
            self.assertEqual((out, written), (['29.3', '29.3'], [])); self.assertTrue(error)

    def test_one_transferred_player_does_not_block_the_league(self):
        moved = {**official_list(), '1h': {'average': Decimal('-5.0'), 'games': 1, 'stats_source': STATS}}
        rows = [(g, bundle(g)) for g in (game(AHEAD, '1'), game(AHEAD, '2'))]
        self.assertEqual(self.run_league(rows, moved), (['-5.0', '29.4'], None, ['1', '2'], True))
        unverified = {**official_list(), '1h': {'average': None, 'games': 1, 'stats_source': STATS}}
        self.assertEqual(self.run_league(rows, unverified)[:2], (['None', '29.4'], None))

    def test_no_usable_saved_average_is_an_error(self):
        for hours in (9, 40):
            g = game(AHEAD)
            out, error, written, _ = self.run_league([(g, bundle(g, hours, average=None))], official.DataError('x'))
            self.assertEqual((out, written), (None, [])); self.assertIn('x', error)

    def test_old_roster_is_refetched_with_all_new_or_all_saved_averages(self):
        g1, g2 = game(AHEAD, '1'), game(AHEAD, '2')
        rows = [(g1, bundle(g1, 40)), (g2, bundle(g2, 9))]
        for bad in (official_list(skip=('1h',)), official.DataError('x')):
            out, error, written, _ = self.run_league(rows, bad)
            self.assertEqual((out, written, self.made), (['29.3', '29.3'], ['1'], ['1'])); self.assertTrue(error)
        self.assertEqual(self.run_league(rows, official_list()), (['29.4', '29.4'], None, ['1', '2'], True))

    def test_roster_failure_writes_nothing(self):
        rows = [(g, bundle(g, h)) for g, h in ((game(AHEAD, '1'), 9), (game(AHEAD, '2'), 40), (game(AHEAD, '3'), 40))]
        out, error, written, _ = self.run_league(rows, official_list(), roster_error='3')
        self.assertEqual((out, error, written), (None, '名簿', []))

    def test_first_time_game_needs_official_averages(self):
        g = game(AHEAD)
        self.assertEqual(self.run_league([(g, None)], official_list()), (['29.4'], None, ['1'], True))
        (self.dir/'players-1.json').unlink()
        out, error, written, _ = self.run_league([(g, None)], official.DataError('x'))
        self.assertEqual((out, written), (None, [])); self.assertIn('x', error)

    def test_average_failure_is_retried_after_two_hours(self):
        def run(hours, error):
            prior = {'games': [1], 'retrieved_at': (NOW - timedelta(hours=hours)).isoformat(), 'lineups': {'BP': {'averages_error': error}}}
            client = mock.Mock(request_count=0)
            fresh = {'games': [], 'errors': [], 'date': None}
            with mock.patch.object(r.next_preview, 'load', return_value=prior), mock.patch.object(r.next_preview, 'write') as w, \
                    mock.patch.object(r.next_preview, 'collect', return_value=fresh) as c:
                out = r.refresh(self.root, 2026, NOW, lambda: client)
            return out.get('reason'), c.called, w.called
        self.assertEqual(run(1, 'x'), ('averages_retry_later', False, False))
        self.assertEqual(run(3, 'x'), (None, True, True))
        self.assertEqual(run(3, None), ('current', False, False))


if __name__ == '__main__':
    unittest.main()
