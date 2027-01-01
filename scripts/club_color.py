"""チーム色の目印（data-club）。12/17 木村さん「色を足して」→ チャッピー案（color.css）。

team_colors.json の正式名・略称と完全に一致したときだけ data-club="略称" を返す。
一致しないチーム（B.ONE など）は空文字で、従来どおりの表示になる。部分一致で推測しない。
表示専用。IL の絞り込みに使う data-team は変えない。
"""
import json
from html import escape
from pathlib import Path

_PATH = Path(__file__).resolve().parent / "team_colors.json"
_SHORT = {}
for _c in json.loads(_PATH.read_text("utf-8"))["clubs"]:
    _SHORT[_c["name"]] = _c["short"]
    _SHORT[_c["short"]] = _c["short"]


def club_attr(team_name):
    short = _SHORT.get((team_name or "").strip())
    return f' data-club="{escape(short, quote=True)}"' if short else ""


def short_name(team_name):
    return _SHORT.get((team_name or "").strip(), team_name or "未確認")
