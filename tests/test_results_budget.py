import re
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

from scripts import official_data as official
from scripts import update_results

ROOT = Path(__file__).resolve().parent.parent
READ_SECONDS = 0.9      # 1回の通信。取得のたびに入る2秒の待ちは Client が足す（実測は合わせて約2.3秒）
DAY = '2026-12-27'


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Page:
    status_code = 200
    content = b''

    def __init__(self, url, text):
        self.url, self.text = url, text

    def raise_for_status(self):
        pass


def read_day(games, max_requests, time_budget):
    """全試合が試合中の日を、本物の fetch_day と Client で読む（通信と時計だけ差し替え）。"""
    clock = Clock()
    keys = {lg: [str(n) for n in range(i * 1000 + 1, i * 1000 + 1 + count)]
            for i, (lg, count) in enumerate(games.items(), 1)}
    tabs = {str(v[0]): k for k, v in official.LEAGUES.items()}

    def fetch(url, timeout):
        clock.sleep(READ_SECONDS)
        return Page(url, url)

    def schedule(page, league, date):
        assert tabs[parse_qs(urlparse(page).query)['tab'][0]] == league
        return {'keys': keys[league], 'no_games': not keys[league], 'complete': True, 'notices': {}, 'notice_dates': {}}

    def game(client, page, key, year, notice=None):
        client.get(official.GAME_FEED + key + '/latestid')
        client.get(official.GAME_FEED + key + '/1.json')
        league = next(lg for lg, ks in keys.items() if key in ks)
        return {'game_id': key, 'competition': league, 'status': 'unconfirmed',
                'starts_at': datetime(2026, 12, 27, 5, 5, tzinfo=timezone.utc).isoformat()}

    client = official.Client(max_requests=max_requests, time_budget=time_budget, fetch=fetch, clock=clock, sleep=clock.sleep)
    found, complete = [], []
    with mock.patch.object(official.time, 'sleep', clock.sleep), \
            mock.patch.object(official, 'parse_schedule', schedule), \
            mock.patch.object(official, 'fetch_game', game):
        for league in official.LEAGUES:
            got, done, _, _ = official.fetch_day(client, 2026, league, DAY)
            found += got
            complete.append(done)
    return client, found, all(complete)


class ResultsBudget(unittest.TestCase):
    def test_old_limits_failed_on_a_24_game_day(self):
        client, _, complete = None, None, None
        try:
            client, _, complete = read_day({'BP': 13, 'B1': 10, 'BN': 1}, 70, 180)
        except official.FetchError as exc:      # 12/27 と同じく、最後の日程ページまで届かない
            self.assertEqual(exc.category, 'budget')
        else:
            self.assertFalse(complete)

    def test_24_games_in_progress_are_all_read(self):
        client, found, complete = read_day({'BP': 13, 'B1': 10, 'BN': 1},
                                           update_results.MAX_REQUESTS, update_results.TIME_BUDGET)
        self.assertTrue(complete)
        self.assertEqual((len(found), client.request_count, client.failures), (24, 75, []))

    def test_34_games_in_progress_are_all_read(self):
        client, found, complete = read_day({'BP': 13, 'B1': 13, 'BN': 8},
                                           update_results.MAX_REQUESTS, update_results.TIME_BUDGET)
        self.assertTrue(complete)
        self.assertEqual((len(found), client.request_count, client.failures), (34, 105, []))

    def test_budgets_fit_the_job_timeout(self):
        workflow = (ROOT / '.github/workflows/results.yml').read_text()
        preview = (ROOT / 'scripts/refresh_next_preview.py').read_text()
        minutes = int(re.search(r'timeout-minutes: (\d+)', workflow).group(1))
        seconds = int(re.search(r'time_budget=(\d+)', preview).group(1))
        self.assertLessEqual(update_results.TIME_BUDGET + seconds + 120, minutes * 60)

    def test_main_uses_the_limits(self):
        with mock.patch.object(official, 'Client', side_effect=RuntimeError('stop')) as made, \
                mock.patch('sys.argv', ['update_results.py', '--season-year', '2026']):
            with self.assertRaises(RuntimeError):
                update_results.main()
        made.assert_called_once_with(max_requests=update_results.MAX_REQUESTS, time_budget=update_results.TIME_BUDGET)


if __name__ == '__main__':
    unittest.main()
