import json
import unittest
from datetime import datetime

from scripts import browse_ui, day_articles, home_sections
from scripts import official_data as official

ALL_STAR = 'SPORTS DEPO B.LEAGUE ALL-STAR ASIA CROSS TOURNAMENT 2027'
LEAGUE = 'りそなグループ B.LEAGUE 2026-27 B.LEAGUE ONE リーグ戦'


def game_page(key, convention, day, time='14:05 TIP OFF'):
    def team(side, name):
        return (f'<div class="team-wrap {side}"><div class="team-point">--</div><div class="team-name">'
                f'<span class="for-pc">{name}クラブ</span><span class="for-sp">{name}</span></div></div>')
    return (f'<meta property="og:url" content="{official.BASE}/game_detail/?ScheduleKey={key}">'
            f'<section class="game-top"><p id="convention-name">{convention}</p>'
            f'<div class="date-wrap"><span class="font-blg">{day}</span></div><span class="time">{time}</span>'
            + team('home', '青森') + team('away', '福島') + '</section><div class="related-links">'
            '<a href="/club_detail/?TeamID=1">青森クラブ</a><a href="/club_detail/?TeamID=2">福島クラブ</a></div>')


class Client:
    """日程 {日: [(試合番号, 大会名)]} だけを返す。"""

    def __init__(self, days):
        self.days, self.failures = days, []
        self.games = {key: (day, name) for day, rows in days.items() for key, name in rows}

    def record_problem(self, url, exc):
        self.failures.append(str(exc))

    def get(self, url):
        if 'ScheduleKey=' in url:
            key = url.rsplit('=', 1)[1]
            day, name = self.games[key]
            return game_page(key, name, f'2027.01.{day:02d}')
        day = int(url.rsplit('=', 1)[1])
        if day not in self.days:
            day = min(d for d in self.days if d > day)
        links = ''.join(f'<a href="/game_detail/?ScheduleKey={k}"></a>' for k, _ in self.days[day])
        return ('<select name="year"><option value="2026" selected></option></select>'
                '<select name="mon"><option value="01" selected></option></select>'
                + ''.join(f'<a class="js_click_data" data-day="{d}"></a>' for d in self.days)
                + f'<li class="js-schedule-date-slider-item is-current"><a data-day="{day}"></a></li>'
                f'<div id="schedule-b2">{links}</div>')


class AllStar(unittest.TestCase):
    now = datetime(2027, 1, 5, 12, 0, tzinfo=official.JST)

    def test_names(self):
        for name in (ALL_STAR, 'インフロニア B.LEAGUE U18 ALL-STAR GAME 2027', 'B.LEAGUE ALL STAR GAME 2027', 'Bリーグ オールスターゲーム'):
            self.assertTrue(official.is_all_star(name), name)
        for name in (LEAGUE, LEAGUE + ' ALL-STAR応援企画', LEAGUE + ' オールスター投票', 'SMALL STAR CUP', 'ALL STARTERS CUP', ''):
            self.assertFalse(official.is_all_star(name), name)

    def test_league_game_on_an_all_star_day_is_kept(self):
        client = Client({15: [('1', ALL_STAR), ('2', LEAGUE + ' ALL-STAR応援企画')]})
        games, complete, _, errors = official.fetch_day(client, 2026, 'B1', '2027-01-15')
        self.assertEqual(([g['game_id'] for g in games], complete, errors), (['2'], True, []))

    def test_other_failure_on_an_all_star_day_is_not_hidden(self):
        client = Client({15: [('1', ALL_STAR), ('2', '第102回天皇杯')]})
        _, complete, _, errors = official.fetch_day(client, 2026, 'B1', '2027-01-15')
        self.assertEqual((complete, len(errors)), (False, 1))

    def test_pages_say_no_league_games_instead_of_no_games(self):
        done = {k: True for k in official.LEAGUES}
        summary = {'date': '2027-01-15', 'games': [], 'schedule_complete': done, 'sources': [], 'errors': []}
        title, body = day_articles.render(summary, '.', [], '2027-01-15 12:00 JST'), browse_ui.day_body(summary)
        home = home_sections.today_block('.', self.now.replace(day=15), [summary])
        for text in (str(title), body, home):
            self.assertIn('リーグ戦', text)
            self.assertNotRegex(text, '(?<!リーグ戦)試合なし|試合はありません')

    def test_day_with_only_all_star_games_is_a_complete_day_without_games(self):
        client = Client({15: [('1', ALL_STAR), ('2', ALL_STAR)]})
        games, complete, _, errors = official.fetch_day(client, 2026, 'B1', '2027-01-15')
        self.assertEqual((games, complete, errors, client.failures), ([], True, [], []))

    def test_next_league_game_after_the_all_star_break_is_found(self):
        client = Client({15: [('1', ALL_STAR)], 16: [('2', ALL_STAR)], 19: [('3', LEAGUE)]})
        games = official.fetch_next_games(client, 2026, 'B1', self.now)
        self.assertEqual([(g['game_id'], g['starts_at'][:10]) for g in games], [('3', '2027-01-19')])

    def test_unknown_competition_still_stops(self):
        client = Client({15: [('1', '第102回天皇杯')], 19: [('3', LEAGUE)]})
        _, complete, _, errors = official.fetch_day(client, 2026, 'B1', '2027-01-15')
        self.assertFalse(complete)
        self.assertEqual(len(errors), 1)
        with self.assertRaises(official.DataError):
            official.fetch_next_games(client, 2026, 'B1', self.now)

    def test_played_all_star_game_with_official_record(self):
        page = '_contexts_s3id.data = ' + json.dumps({'Game': {'ScheduleKey': 1, 'Year': 2026, 'ConventionNameJ': ALL_STAR}})
        with self.assertRaises(official.AllStarGame):
            official.parse_game(page, '1', 2026)


if __name__ == '__main__':
    unittest.main()
