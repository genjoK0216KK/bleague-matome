import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import home_sections


class GamesLine(unittest.TestCase):
    def test_season_eff_link_stays_when_no_schedule_is_saved(self):
        with tempfile.TemporaryDirectory() as root:
            html = home_sections.games_line(Path(root), datetime(2026, 10, 31, 12), [])
        self.assertIn('今日の試合：日程を確認中', html)
        self.assertIn('href="next-games.html">今季平均EFFのベスト5・サブ5 ›</a>', html)
        self.assertNotIn('試合の詳細', html)



class HomeH1(unittest.TestCase):
    """11/29 検索対策：トップの h1 はちょうど1つ（GOO-137）。"""

    def test_every_variant_starts_with_one_h1(self):
        from unittest import mock
        for variant in ('C', 'A', 'B', 'current'):
            with mock.patch.object(home_sections, '_home_body', return_value='<section>本文</section>'):
                html = home_sections.home(Path('.'), [], [], [], variant=variant)
            self.assertTrue(html.startswith(home_sections.HOME_H1))
            self.assertEqual(html.count('<h1'), 1)

    def test_published_index_has_exactly_one_h1(self):
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertEqual(html.count('<h1'), 1)

    def test_body_sections_add_no_h1(self):
        import inspect
        src = inspect.getsource(home_sections._home_body)
        self.assertNotIn('<h1', src)


if __name__ == '__main__':
    unittest.main()
