"""B.ONE・B.NEXT の順位表（取得と固定ページ）。"""
import re
import unittest
from unittest import mock

from scripts import fetch, fixed_pages


def row(team, rank='1'):
    return dict(rank=rank, team=team, w='26', l='4', pct='.867', gb='--', pf='2724', pa='2328', diff='396')


def table(team):
    return {'updated': '2026-12-29 19:08', 'source': 'https://example.com/', 'started': True,
            'groups': [{'name': '北地区', 'rows': [row(team)]}]}


class FetchLower(unittest.TestCase):
    def fetch(self, results, previous=None, premier=()):
        with mock.patch.object(fetch, 'fetch_standings', side_effect=results), mock.patch.object(fetch, 'record'):
            return fetch.fetch_lower_standings(previous, premier)

    def test_both_leagues_are_kept_with_their_names(self):
        got = self.fetch([table('越谷アルファーズ'), table('ウォルガ湘南')])['leagues']
        self.assertEqual({k: v['name'] for k, v in got.items()}, {'B1': 'B.ONE', 'BN': 'B.NEXT'})

    def test_failed_league_keeps_the_previous_table_and_time(self):
        old = {'leagues': {'BN': dict(table('ウォルガ湘南'), updated='2026-12-28 17:40')}}
        got = self.fetch([table('越谷アルファーズ'), None], old)['leagues']
        self.assertEqual(got['BN']['updated'], '2026-12-28 17:40')

    def test_nothing_is_saved_when_both_fail(self):
        self.assertIsNone(self.fetch([None, None], {'leagues': {'B1': table('越谷アルファーズ')}}))

    def test_premier_table_is_never_shown_as_a_lower_league(self):
        self.assertIsNone(self.fetch([table('仙台89ERS'), table('仙台89ERS')], premier={'仙台89ERS'}))


class LowerPage(unittest.TestCase):
    def test_official_numbers_and_both_sections(self):
        body = fixed_pages.lower_body({'leagues': {'B1': table('越谷アルファーズ'), 'BN': table('ウォルガ湘南')}})
        for text in ('越谷アルファーズ', 'ウォルガ湘南', '.867', '<h3>北地区</h3>', 'id="up"'):
            self.assertIn(text, body)
        self.assertNotIn('確認中', body)

    def test_missing_data_says_checking_and_keeps_the_rest(self):
        for lower in ({}, {'leagues': {'B1': dict(table('越谷アルファーズ'), started=False)}}):
            body = fixed_pages.lower_body(lower)
            self.assertEqual(body.count('順位表を確認中です'), 2)
            self.assertIn('昇格のしくみ', re.sub('<[^>]+>', '', body))


if __name__ == '__main__':
    unittest.main()
