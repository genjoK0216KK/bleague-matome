import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from club_color import club_attr


class ClubAttr(unittest.TestCase):
    def test_full_and_short_name(self):
        self.assertEqual(club_attr('千葉ジェッツ'), ' data-club="千葉J"')
        self.assertEqual(club_attr('千葉J'), ' data-club="千葉J"')

    def test_unknown_team_has_no_attr(self):
        for name in ('福井ブローウィンズ', '名古屋', '', None, '未確認'):
            self.assertEqual(club_attr(name), '')


if __name__ == '__main__':
    unittest.main()
