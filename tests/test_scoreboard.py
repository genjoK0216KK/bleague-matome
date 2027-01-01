"""Shared page chrome and game states, entirely offline."""
import json
import re
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup
from scripts import (browse_ui, fixed_pages, home_sections, injury_page, next_preview,
                     official_data, page_assets, refresh_listings, stats, thumb_auto)

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2027, 1, 2, 16, tzinfo=official_data.JST)


def page(text):
    return BeautifulSoup(text, 'html.parser')


def game(key, **changes):
    base = dict(game_id=str(key), home='信州', away='仙台', competition='BP',
                starts_at='2027-01-02T14:05:00+09:00', source='official',
                status='final', ended=True, fixed=True, home_score=98, away_score=88)
    return dict(base, **changes)


def day(games, date='2027-01-02', **changes):
    return dict(date=date, games=games, schedule_complete=dict.fromkeys(official_data.LEAGUES, True), **changes)


class PageFiles(unittest.TestCase):
    def test_daily_article_upgrade_does_not_reserialize_body(self):
        body = '<article class="article"><h1>球団 &amp; 選手</h1>\n<p>試合</p><!-- 保持 --></article>'
        legacy = ('<html><head><title>T</title><meta name="theme-color" content="#151A18">'
                  + ''.join(f"<link href='./{name}.css?v=3' rel='stylesheet' />" for name in
                            ('style', 'compact', 'auto', 'color', 'design-system', 'night', 'match-reading'))
                  + '<script src="site-nav.js?v=1" defer></script></head><body class="old">'
                  + '<header class="hdr"><nav>旧</nav></header><main class="wrap">' + body + '</main></body></html>')

        def upgrade(html):
            return page_assets.prepare(html, 'article-daily-20270101.html', {'ga4_id': 'G-TEST'})

        result = upgrade(legacy)
        self.assertEqual(result, upgrade(result))
        self.assertIn(body, result)
        self.assertEqual(thumb_auto.article_text(legacy), thumb_auto.article_text(result))
        self.assertEqual(result.count('stylesheet'), 1)
        self.assertIn(page_assets.THEME_CSS, result)
        self.assertEqual(result.count(page_assets.SITE_JS), 1)
        self.assertNotIn('site-nav.js', result)
        self.assertEqual(len(page(result).select('header.mast')), 1)
        self.assertEqual(page(result).select_one('meta[name="theme-color"]')['content'], '#090B0E')

    def test_calendar_moves_to_head_once(self):
        raw = ('<html><head></head><body><section class="schedule-calendar"></section>'
               '<link rel="stylesheet" href="schedule-calendar.css?v=1">'
               '<script src="schedule-calendar.js"></script><script defer src="game-browser.js"></script></body></html>')
        result = page_assets.ensure(raw, '')
        self.assertEqual(result, page_assets.ensure(result, ''))
        self.assertEqual(result.count('stylesheet'), 2)
        self.assertEqual(result.count('schedule-calendar.js'), 1)
        self.assertIn(page_assets.CALENDAR, result.split('</head>')[0])
        self.assertIn('schedule-calendar.css?v=2', result)
        self.assertNotIn('schedule-calendar.css?v=1', result)
        self.assertNotIn('game-browser.js', result)

    def test_standalone_stats_and_il_share_version(self):
        for name in ('stats.html', 'article-stats-20270101.html', 'injury.html', 'next-games.html'):
            result = stats.page('題', '説明', name, '<h1>見出し</h1>')
            self.assertEqual(result.count(page_assets.THEME_CSS), 1)
            self.assertEqual(result.count(page_assets.SITE_JS), 1)
            self.assertEqual(result.count('stylesheet'), 1)
            self.assertEqual(result.count('class="skip"'), 1)
            self.assertEqual(page(result).select_one('.mast [aria-current]')['href'],
                             'stats.html' if 'stats' in name else name)

    def test_refresh_changes_only_the_featured_articles(self):
        updated = dict(href='article-daily-20270101.html', title='更新後', date='2027.01.01')
        old = home_sections.featured([dict(updated, title='更新前')])
        raw = ('<html><head></head><body><header class="hdr"></header><main class="wrap">'
               '<div class="front">' + old + '<section class="ladder">順位表</section></div>'
               '</main></body></html>')
        doc = {'index.html': page_assets.prepare(raw, 'index.html', {})}
        original = doc['index.html']
        with patch.object(refresh_listings, '_read', side_effect=lambda _, fn: doc[fn]), \
                patch.object(refresh_listings, '_write', side_effect=lambda _, fn, text: doc.update({fn:text})) as write, \
                patch.object(refresh_listings.build, 'site_config', return_value={}):
            refresh_listings.refresh_index('.', [updated])
            refresh_listings.refresh_index('.', [updated])
        self.assertEqual(doc['index.html'], original.replace('更新前', '更新後'))
        self.assertEqual(write.call_count, 1)

    def test_club_markers_and_scoreboard_contrast(self):
        css = (ROOT / 'site.css').read_text()
        rules = dict((short, (color, ink)) for short, color, ink in re.findall(
            r'\[data-club="([^"]+)"\] \{ --club: (#[0-9A-Fa-f]{6}); --ink: (#000|#fff); \}', css))
        clubs = json.loads((ROOT / 'scripts/team_colors.json').read_text())['clubs']
        self.assertEqual(set(rules), {club['short'] for club in clubs})
        faces = {name: (face, ink) for name, face, ink in re.findall(
            r'\.team\[data-club="([^"]+)"\] \{ (?:--face: (#[0-9A-F]{6}); )?--ink: (#fff|#000) \}', css)}
        for club in clubs:
            color, ink = rules[club['short']]
            self.assertEqual(color, club['color'])
            face, ink = faces.get(club['short'], (None, ink))
            color = face or color
            if club['short'] in ('千葉J','三遠','京都','富山','A東京','大阪','名古屋D'):
                self.assertEqual(ink, '#fff')
            rgb = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
            linear = [c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in rgb]
            y = sum(a*b for a, b in zip(linear, (.2126, .7152, .0722)))
            ratios = {'#fff': 1.05/(y+.05), '#000': (y+.05)/.05}
            self.assertGreaterEqual(ratios[ink], 4.5)


class Scoreboard(unittest.TestCase):
    def arena(self, rows, now=NOW):
        with patch.object(home_sections.next_preview, 'load', return_value=None):
            return page(home_sections.arena(ROOT, rows, now))

    def test_after_midnight_and_before_tipoff(self):
        now = NOW.replace(hour=0, minute=1)
        early = [game(i, status='scheduled', ended=False, fixed=False, home_score=None, away_score=None)
                 for i in range(10)]
        rows = [day(early), day([game(20, starts_at='2027-01-01T08:05:00+00:00')], date='2027-01-01')]
        top = self.arena(rows, now)
        self.assertIn('1月1日（金）', top.select_one('.section-head').text)
        self.assertNotIn('今日', top.text)
        self.assertEqual(len(top.select('.match')), 1)
        self.assertEqual(len(top.select('.fixtures li')), 3)
        self.assertIn('全10試合', top.select_one('.fixtures').text)
        self.assertIn('1月2日（土）', top.select_one('.fixtures').text)
        archive = page(browse_ui.results('.', now, rows))
        self.assertEqual(archive.section['data-default'], 'day-2027-01-01')
        today = archive.select_one('#day-2027-01-02')
        self.assertEqual(len(today.select('.pending')), 10)
        self.assertFalse(today.select('.win-mark'))
        self.assertEqual({e.text for e in today.select('strong')}, {'—'})

    def test_partial_and_unconfirmed_results_with_fetch_failure(self):
        pending = game(2, status='unconfirmed', fixed=False, ended=False, home_score=0, away_score=0)
        row = day([game(1), pending, game(3, status='postponed'), game(4, status='cancelled')],
                  fetch_status={'state': 'fetch_failed', 'failing_since': '15:00', 'last_checked_at':'14:50'})
        top = self.arena([row])
        self.assertIn('14:50', top.select_one('.fetch-alert').text)
        self.assertIn('公式記録未確定', top.text)
        board = page(browse_ui.results('.', NOW, [row]))
        self.assertIn('取得できていません', board.text)
        self.assertIn('取得失敗', board.text)
        self.assertIn('中止', board.text)
        self.assertIn('延期', board.text)
        self.assertEqual(len(board.select('.match')), 1)
        self.assertEqual([e.text for e in board.select('.pending strong')], ['—']*3)
        self.assertFalse(board.select('.pending .win-mark'))

    def test_no_result_before_first_final(self):
        row = day([game(1, status='scheduled', ended=False, fixed=False, home_score=None, away_score=None)])
        top = self.arena([row], NOW.replace(hour=10))
        self.assertFalse(top.select('.match'))
        self.assertIn('14:05', top.text)
        self.assertNotIn('勝利', top.text)
        active = self.arena([row])
        self.assertIn('公式記録未確定', active.text)
        self.assertFalse(active.select('.fixtures li'))

    def test_ten_finals_sort_across_timezones_and_keep_all_games(self):
        games = [game(i) for i in range(9)] + [game(10, starts_at='2027-01-02T06:30:00+00:00',
                                                    home='神戸', home_score=80, away_score=101)]
        row = day(games)
        top = self.arena([row])
        self.assertEqual(len(top.select('.match')), 3)
        self.assertIn('全10試合', top.text)
        self.assertEqual(top.select_one('.team span').text, '神戸')
        self.assertEqual(top.select_one('.team b').parent.strong.text, '101')
        board = page(browse_ui.results('.', NOW, [row]))
        self.assertEqual(len(board.select('.match')), 3)
        self.assertEqual(len(board.select('.match-row')), 7)
        self.assertEqual(board.text.count('勝利'), 10)

    def test_competitions_unknown_colours_and_tie(self):
        row = day([game(1, competition='B1'), game(2, competition='BN'),
                   game(3, competition='代表戦', home='日本', away='レバノン', away_score=98)])
        board = page(browse_ui.results('.', NOW, [row]))
        for label in ('B.ONE', 'B.NEXT', '代表戦'):
            self.assertIn(label, board.text)
        neutral = board.select('.match')[-1]
        self.assertFalse(neutral.select('[data-club],b'))
        self.assertEqual(neutral.select_one('.team span').text, '日本')

    def test_overtime_requires_matching_team_minutes(self):
        players = [dict(Category=1, PeriodCategory=18, PlayTime='45:00', TeamID=t)
                   for t in ('1','2') for _ in range(5)]
        g = game(1, players=players, home_id='1', away_id='2')
        self.assertIn('延長終了', self.arena([day([g])]).text)
        self.assertIn('延長終了', browse_ui.match_row(g, '2027-01-02', NOW))
        players.pop()
        self.assertEqual(browse_ui.final_state(g), '終了')

    def test_empty_is_different_from_unknown(self):
        self.assertIn('リーグ戦はありません', self.arena([day([])]).text)
        self.assertIn('確認中', self.arena([]).text)
        row = day([])
        row['schedule_complete']['BN'] = False
        self.assertIn('確認中', self.arena([row]).text)
        self.assertIn('日程未確認', browse_ui.day_body(row))


class FixedDestinations(unittest.TestCase):
    def test_standings_preserve_all_nine_columns_and_club(self):
        row = dict(rank='1', team='信州ブレイブウォリアーズ', w='10', l='0', pct='1.000',
                   gb='--', pf='950', pa='880', diff='70')
        table = page(fixed_pages.table_html(dict(rows=[row]))).select_one('.tblwrap table')
        self.assertEqual([c.text for c in table.select('thead th')],
                         ['順位', 'クラブ', '勝', '負', '勝率', '差', '得点', '失点', '得失差'])
        self.assertEqual([c.text for c in table.select('tbody tr > *')], list(row.values()))
        self.assertEqual(table.select_one('th[scope=row]')['data-club'], '信州')

    def test_flash_reuses_archive_and_keeps_pending_states(self):
        now = NOW.replace(hour=11)
        pending = game(5, status='scheduled', ended=False, fixed=False, home_score=None, away_score=None)
        row = day([game(i) for i in range(4)] + [pending, game(6, status='postponed')])
        body = fixed_pages.results_body([row], now)
        self.assertIn(browse_ui.day_body(row, now=now, featured=True), body)
        doc = page(body)
        self.assertEqual(len(doc.select('.match')), 3)
        self.assertEqual(len(doc.select('.match-row:not(.pending)')), 1)
        self.assertEqual([t.text for t in doc.select('.pending time')], ['14:05'])
        self.assertEqual([t.text for t in doc.select('.pending strong')], ['—', '—'])
        self.assertIn('延期', doc.select('.pending')[-1].text)

    def test_preview_expiry_survives_full_and_partial_chrome(self):
        now = NOW.replace(hour=10)
        state = day([game(1, status='scheduled', ended=False, fixed=False)], errors=[],
                    retrieved_at=now.isoformat(), lineups={'BP': {'teams': []}})
        for stamp, deadline in [(now.isoformat(), '2027-01-03T00:00:00+09:00'),
                                ('2027-01-01T00:00:00+09:00', '2027-01-02T12:00:00+09:00')]:
            state['lineups']['BP']['retrieved_at'] = stamp
            self.assertEqual(next_preview.valid_until(state).isoformat(), min(deadline, '2027-01-02T14:05:00+09:00'))
            html = next_preview.render(state, now)
            for text in (html, page_assets.prepare(html, 'next-games.html', {})):
                doc = page(text)
                box = doc.select_one('article.next-preview')
                self.assertEqual(box['data-preview-valid-until'], deadline)
                self.assertEqual(box['data-preview-start'], '2027-01-02T14:05:00+09:00')
                self.assertEqual(box.h1.text, next_preview.TITLE)
                self.assertEqual(box.select_one('.next-fixtures time').text, '14:05')
                self.assertEqual([s['data-club'] for s in box.select('.next-fixtures span')], ['信州', '仙台'])
                self.assertTrue(box.select_one('.preview-selection#daily-lineups'))
                self.assertTrue(box.select_one('.preview-selection #fantasy-forecast'))
                self.assertEqual(len(doc.select('script[src^="next-preview.js?v="]')), 1)

    def test_empty_preview_has_no_deadline(self):
        doc = page(next_preview.render(dict(games=[], errors=[]), NOW))
        self.assertTrue(doc.select_one('.empty-games'))
        self.assertFalse(doc.select('[data-preview-valid-until], .next-fixtures'))

    def test_injury_search_keys_primary_dates_and_disclosure(self):
        row = dict(active=True, name='名前', team='信州', league='B.PREMIER', notice_date='12月31日',
                   registered_date='12月30日', unavailable_until='1月29日', announced_date='12月31日')
        doc = page(injury_page.render(dict(records=[row], retrieved_at=NOW.isoformat()), NOW))
        card = doc.select_one('#il-active .il-card')
        self.assertEqual((card['data-name'], card['data-team'], card['data-club']), ('名前', '信州', '信州'))
        self.assertEqual([e.text for e in card.select(':scope > dl dd')], ['12月30日', '1月29日'])
        self.assertIn('復帰予定日ではありません', card.dl.text)
        self.assertEqual([e.text for e in card.select('details dd')], ['12月31日', '公示なし'])
        self.assertTrue(doc.select_one('#il-q'))
        self.assertEqual(doc.select('#il-team option')[-1].text, '信州')
