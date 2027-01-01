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
        self.assertIn('href="next-games.html">次の試合の登録選手ベスト5 ›</a>', html)
        self.assertNotIn('試合の詳細', html)



class HomeH1(unittest.TestCase):
    """11/29 検索対策：トップの h1 はちょうど1つ（GOO-137）。"""

    def test_every_variant_renders_exactly_one_h1_first(self):
        # 各案の並びを実際に描いて、先頭に h1 がちょうど1つあることを見る（呼び出し先が h1 を足しても気づける）
        from scripts import preview_data
        now = datetime(2026, 11, 29, 12, tzinfo=preview_data.JST)
        for root in (ROOT, None):
            for variant in ('arena', 'C', 'A', 'B', 'current'):
                with self.subTest(variant=variant, root='repo' if root else 'empty'):
                    if root is None:
                        with tempfile.TemporaryDirectory() as tmp:
                            html = home_sections.home(Path(tmp), [], [], [], variant=variant, now=now)
                    else:
                        html = home_sections.home(root, [], [], [], variant=variant, now=now)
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
