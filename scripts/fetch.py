#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
バスケまとめ - データ取得スクリプト

取得元:
  1. B.LEAGUE公式サイト ニュース一覧 (HTML)
  2. B.LEAGUE公式サイト 順位表 (HTML)
  3. バスケット・カウント RSS
  4. まとめブログの RSS（MATOME_FEEDS。国内の話題＋日本人選手・超有名選手の海外の話題のみ）
  5. B.PREMIER 各クラブ公式サイトの RSS（CLUB_FEEDS。契約・けが・記録など選手とチームの動きだけ）

出力:
  data/news.json      … 見出し・URL・日付・出典（本文は保存しない）
  data/standings.json … 順位表
  data/standings-lower.json … B.ONE・B.NEXT の順位表
  data/matome.json    … まとめブログの見出し・URL・日付・出典（本文は保存しない）

方針:
  - 記事本文は一切保存・転載しない。見出しとリンクのみを扱う「まとめ」形式。
  - robots.txt を尊重し、リクエスト間に待機を入れる。
  - 取得に失敗しても既存データを壊さない（前回分を維持する）。
"""

import html
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup

JST = timezone(timedelta(hours=9))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")

UA = (
    "Mozilla/5.0 (compatible; BleagueMatomeBot/1.0; "
    "+https://basuke-matome.jp/about.html)"
)
HEADERS = {"User-Agent": UA, "Accept-Language": "ja,en;q=0.8"}
TIMEOUT = 25
SLEEP = 2.0

# 保持する記事数の上限（これを超えた古い記事は捨てる）
MAX_NEWS = 240


# ---------------------------------------------------------------- utilities

def log(msg):
    print(f"[fetch] {msg}", flush=True)


# ------------------------------------------------- bounded retry & diagnostics
# 一時的な失敗（429/5xx・接続断・タイムアウト）だけを、回数と時間に上限をつけて再試行する。
# 取得元・頻度は増やさない。ニュース・まとめ・順位表・robots.txt の取得と待ちは RUN_BUDGET 秒の予算内で行う。
# 制約：requests の timeout は「接続」と「受信の間隔」の上限で、少量ずつ受信が続く場合の総時間は保証しない。
#       fetch.py 全体の厳密な120秒保証ではない。
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
RETRY_WAITS = (5, 15)       # 2回目・3回目の前の待ち（1URL最大3回）
URL_MAX_ELAPSED = 60        # 1URLにかける実時間の上限（GETと待ちを含む）
MIN_ATTEMPT = 5             # これより残り時間が少なければ新しいGETを始めない
RUN_BUDGET = 120            # 1回の fetch.py 全体で取得に使う時間の上限（update.yml は通常8〜11分・上限15分）

_clock = time.monotonic
_sleep = time.sleep
_run_started = None
REPORT = []                 # 取得元ごとの結果（公開情報のみ：URL・種類・HTTP状態・例外名・回数・件数）


class FetchFailure(Exception):
    """取得失敗。category: http / network / budget"""

    def __init__(self, url, category, status=None, kind="", attempts=0):
        super().__init__(f"{category}: {kind}" + (f" HTTP {status}" if status else ""))
        self.url, self.category, self.status, self.kind, self.attempts = url, category, status, kind, attempts


def record(source, url, category, status=None, kind="", attempts=0, items=None, total=None, note=""):
    """category: ok / empty（0件）/ parse（形式不一致）/ http / network / budget / robots"""
    entry = {"source": source, "url": url, "category": category, "http_status": status,
             "type": kind, "attempts": attempts, "items": items, "entries": total}
    if note:
        entry["note"] = note[:200]
    REPORT.append(entry)
    return entry


def record_failure(source, exc):
    return record(source, exc.url, exc.category, exc.status, exc.kind, exc.attempts)


def _run_left():
    global _run_started
    if _run_started is None:
        _run_started = _clock()
    return RUN_BUDGET - (_clock() - _run_started)


def get(url, request=None, run_left=None, pause=None):
    """GET。一時障害だけ最大3回。1URL 60秒・実行全体 RUN_BUDGET 秒を超えない。
    run_left・pause を渡すと、別枠の時間予算・礼儀の待ちで動く（クラブ公式サイト用）。"""
    request = request or requests.get
    run_left = run_left or _run_left
    pause = SLEEP if pause is None else pause
    started, attempt = _clock(), 0
    while True:
        left = min(URL_MAX_ELAPSED - (_clock() - started), run_left())
        if left < MIN_ATTEMPT:
            raise FetchFailure(url, "budget", kind="BudgetExhausted", attempts=attempt)
        attempt += 1
        log(f"GET {url}" + (f"（{attempt}回目）" if attempt > 1 else ""))
        status, kind, retry = None, "", False
        try:
            r = request(url, headers=HEADERS, timeout=min(TIMEOUT, left))
            status = r.status_code
            r.raise_for_status()
            r.encoding = r.apparent_encoding or r.encoding
            r.fetch_attempts = attempt          # 実際の試行回数（回復した場合も記録に残す）
            # 礼儀の待ちも、URLごとの残り時間と実行全体の残り時間を超えない
            _sleep(min(pause, max(0.0, run_left()), max(0.0, URL_MAX_ELAPSED - (_clock() - started))))
            return r
        except requests.HTTPError as e:
            kind, retry, category = type(e).__name__, status in RETRY_STATUS, "http"
        except (requests.ConnectionError, requests.Timeout) as e:
            kind, retry, category = type(e).__name__, True, "network"
        except requests.RequestException as e:
            kind, retry, category = type(e).__name__, False, "network"
        wait = RETRY_WAITS[attempt - 1] if attempt <= len(RETRY_WAITS) else None
        elapsed = _clock() - started
        if (not retry or wait is None or elapsed + wait + MIN_ATTEMPT > URL_MAX_ELAPSED
                or run_left() < wait + MIN_ATTEMPT):
            raise FetchFailure(url, category, status, kind, attempt)
        log(f"  一時的な失敗（{kind}{' HTTP ' + str(status) if status else ''}）。{wait}秒後に再試行")
        _sleep(wait)


def annotate(report=None):
    """GitHub の注記として取得元ごとの結果を出す（ジョブログが読めなくても残る）。"""
    for e in report if report is not None else REPORT:
        level = "notice" if e["category"] == "ok" else "warning"
        print(f"::{level}::fetch source={e['source']} category={e['category']} http={e['http_status']} "
              f"type={e['type'] or '-'} attempts={e['attempts']} items={e['items']} entries={e['entries']} "
              f"url={e['url']}" + (f" note={e['note']}" if e.get("note") else ""), flush=True)


def clean(text):
    """全角スペースや連続空白、HTMLの名残を整理する。"""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", html.unescape(text))
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("　", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    log(f"wrote {os.path.relpath(path, ROOT)}")


# ------------------------------------------------------------- categorising

CATEGORY_RULES = [
    # (カテゴリ, 正規表現)
    ("iseki", r"移籍|契約|加入|退団|獲得|残留|自由交渉|新加入|入団|選手登録|解除|オファー"),
    ("kekka", r"試合結果|ハイライト|勝利|敗戦|白星|黒星|決勝|準決勝|優勝|(?<![\d/.-])\d{1,3}[-−―]\d{1,3}(?![\d/.-])"),
    ("data",  r"順位|日程|スケジュール|開幕|ランキング|スタッツ|成績|レギュレーション"),
]


def categorise(title):
    for cat, pattern in CATEGORY_RULES:
        if re.search(pattern, title):
            return cat
    return "sokuho"


CATEGORY_LABEL = {
    "kekka": "試合結果",
    "sokuho": "速報",
    "iseki": "移籍情報",
    "data": "順位・日程",
}


# --------------------------------------------------------- source: official

BLEAGUE_NEWS_URL = "https://www.bleague.jp/news/"
DATE_RE = re.compile(r"(20\d{2})[.\-/年](\d{1,2})[.\-/月](\d{1,2})")


def parse_date(text):
    m = DATE_RE.search(text or "")
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    try:
        return datetime(y, mo, d, tzinfo=JST).strftime("%Y-%m-%d")
    except ValueError:
        return None


# 公式一覧のリンクには「見出し＋カテゴリラベル＋見出し（再掲）」がまとめて
# 入っているため、ラベルを外したうえで重複を畳む。
CATEGORY_TOKEN_RE = re.compile(
    r"[*・]?\s*(?:RELEASE|ANNOUNCEMENT|CLUB\s*/\s*GAME|TICKET|BROADCAST"
    r"|GOODS|NATIONAL\s+TEAM|COLUMN)\s*"
)


def tidy_title(title):
    text = CATEGORY_TOKEN_RE.sub(" ", title)
    text = re.sub(r"\s+", " ", text).strip(" *・")
    n = len(text)
    for k in range(n // 2, 7, -1):
        if k * 2 < n - 3:
            break
        if text[:k].strip() == text[n - k:].strip():
            return text[:k].strip()
    return text


def fetch_bleague_news():
    """
    公式ニュース一覧から見出し・URL・日付を抜き出す。

    クラス名の変更に強くするため、CSSセレクタではなく
    「ニュース詳細へのリンクであること」を手がかりに探索する。
    """
    items = []
    try:
        page = get(BLEAGUE_NEWS_URL)
        soup = BeautifulSoup(page.text, "html.parser")
    except FetchFailure as e:
        log(f"!! B.LEAGUE公式の取得に失敗: {e}")
        record_failure("B.LEAGUE公式", e)
        return items
    except Exception as e:  # noqa: BLE001  想定外も従来どおり既存データ維持。ただし種類を記録する
        log(f"!! B.LEAGUE公式の処理に失敗: {e}")
        record("B.LEAGUE公式", BLEAGUE_NEWS_URL, "other", kind=type(e).__name__, note=str(e))
        return items

    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not re.search(r"news_detail|/news/[a-z]+\.html", href):
            continue
        url = requests.compat.urljoin(BLEAGUE_NEWS_URL, href)
        if url in seen:
            continue

        raw = a.get_text(" ", strip=True)
        date = parse_date(raw)
        title = tidy_title(clean(DATE_RE.sub("", raw, count=1)))
        if len(title) < 6:
            continue

        seen.add(url)
        items.append({
            "title": title,
            "url": url,
            "source": "B.LEAGUE公式",
            "date": date or datetime.now(JST).strftime("%Y-%m-%d"),
        })

    log(f"B.LEAGUE公式: {len(items)}件")
    # 読めたのに見出しが0件 = ページ構成の変化か空ページ。成功扱いにしない。
    record("B.LEAGUE公式", BLEAGUE_NEWS_URL, "ok" if items else "empty", page.status_code,
           attempts=page.fetch_attempts, items=len(items),
           note="" if items else "ニュース詳細へのリンクが見つからない")
    return items


# ------------------------------------------------------------- source: rss

RSS_FEEDS = [
    ("バスケット・カウント", "https://basket-count.com/feed"),
]

# Bリーグ／日本代表に関係ない記事（NBA・大学等）を落とすためのゆるいフィルタ
RELEVANT_RE = re.compile(
    r"B\.?リーグ|B\.?LEAGUE|Bプレミア|B\.PREMIER|日本代表|"
    r"レバンガ|仙台|秋田|茨城|宇都宮|群馬|千葉|アルバルク|A東京|サンロッカーズ|川崎|横浜|"
    r"富山|信州|三遠|三河|名古屋|滋賀|京都|大阪|神戸|島根|広島|佐賀|長崎|琉球|"
    r"ブレックス|ジェッツ|ドラゴンフライズ|ヴェルカ|キングス|スサノオ|グラウジーズ|"
    r"ハンナリーズ|エヴェッサ|ストークス|レイクス|ネオフェニックス|シーホース|"
    r"ブレイブサンダース|ビー・コルセアーズ|クレインサンダーズ|ノーザンハピネッツ|ロボッツ|"
    r"バルーナーズ|アルティーリ|89ERS|ダイヤモンドドルフィンズ|ブレイブウォリアーズ",
    re.I,
)


def fetch_rss(name, url):
    items = []
    try:
        page = None
        page = get(url)
        root = ElementTree.fromstring(page.content)
    except FetchFailure as e:
        log(f"!! {name} の取得に失敗: {e}")
        record_failure(name, e)
        return items
    except ElementTree.ParseError as e:
        log(f"!! {name} のRSSを解釈できません: {e}")
        record(name, url, "parse", page.status_code, type(e).__name__, page.fetch_attempts, note=str(e))
        return items
    except Exception as e:  # noqa: BLE001
        log(f"!! {name} の処理に失敗: {e}")
        record(name, url, "other", kind=type(e).__name__, note=str(e))
        return items

    total = 0
    for entry in root.iter("item"):
        total += 1
        title = clean((entry.findtext("title") or ""))
        link = (entry.findtext("link") or "").strip()
        if not title or not link:
            continue
        if not RELEVANT_RE.search(title):
            continue
        items.append({
            "title": title,
            "url": link,
            "source": name,
            "date": parse_date(entry.findtext("pubDate") or "")
                    or _parse_rfc822(entry.findtext("pubDate"))
                    or datetime.now(JST).strftime("%Y-%m-%d"),
        })

    log(f"{name}: {len(items)}件")
    # entries=0 は空フィード（失敗扱い）。entries>0 で items=0 は関係する記事が無いだけ（成功）。
    record(name, url, "ok" if total else "empty", page.status_code, attempts=page.fetch_attempts,
           items=len(items), total=total)
    return items


def _parse_rfc822(value):
    if not value:
        return None
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z"):
        try:
            return datetime.strptime(value.strip(), fmt).astimezone(JST).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


# ------------------------------------------------------ source: まとめブログ

# まとめブログの新着見出し（本文は保存しない）。robots.txt で取得が許可されているものだけ。
MATOME_FEEDS = [
    ("バスケまとめ・COM", "https://basketballbbs.com/?feed=rss2"),
    # 同じブログのBリーグカテゴリ（全体フィードはNBAが多く、国内の話題がすぐ流れるため）
    ("バスケまとめ・COM", "https://basketballbbs.com/category/bleague/feed/"),
    ("NBAまとめ！", "http://nbama.blog.fc2.com/?xml"),
]
MAX_MATOME = 240

# 海外の話題でも載せてよい日本人選手（表記ゆれも並べる）
JP_PLAYERS = [
    "八村塁", "八村", "河村勇輝", "河村", "富永啓生", "富永", "渡邊雄太", "渡邊", "渡辺雄太",
    "馬場雄大", "馬場", "山崎一渉", "ジェイコブス晶", "ジェイコブス",
    # 国内で話題になりやすい選手（チーム名が見出しに無くても国内の話題として拾う）
    "田臥勇太", "田臥", "富樫勇樹", "富樫", "比江島慎", "比江島", "ホーキンソン",
    "吉井裕鷹", "金近廉", "テーブス海", "西田優大", "齋藤拓実", "岸本隆一", "辻直人",
]
# 海外の話題でも載せてよい超有名選手
STAR_PLAYERS = [
    "カリー", "ヨキッチ", "レブロン", "ドンチッチ", "ウェンバンヤマ", "ウェンビー", "ヤニス",
    "アデトクンボ", "デュラント", "SGA", "ギルジャス", "ギルジャス=アレクサンダー",
    "ギルジャス・アレクサンダー", "エドワーズ", "テイタム",
]

# 国内の話題（Bリーグ関連の既存 RELEVANT_RE に加えて）
DOMESTIC_RE = re.compile(
    r"日本代表|アカツキ|Wリーグ|WリーグW|女子日本代表|高校|大学|インカレ|ウインターカップ|"
    r"ウィンターカップ|インターハイ|U18|U-18|U19|U-19|3x3|3×3|3X3|天皇杯|皇后杯|"
    r"B1|B2|B3|Bワン|B\.ONE|Bネクスト|B\.NEXT|EASL|ホーバス|トム・ホーバス",
    re.I,
)
# 海外（NBAなど）の話題の目印
OVERSEAS_RE = re.compile(
    r"NBA|WNBA|NCAA|Gリーグ|ユーロリーグ|"
    r"レイカーズ|ウォリアーズ|セルティックス|ネッツ|ニックス|シクサーズ|76ers|ラプターズ|"
    r"ブルズ|キャバリアーズ|キャブス|ピストンズ|ペイサーズ|バックス|ホークス|ホーネッツ|"
    r"ヒート|マジック|ウィザーズ|ナゲッツ|ティンバーウルブズ|(?<!クレイン)(?<!ブレイブ)サンダー(?![ズス])|"
    r"ブレイザーズ|ジャズ|クリッパーズ|サンズ|マーベリックス|マブス|ロケッツ|"
    r"グリズリーズ|ペリカンズ|スパーズ",
    re.I,
)
# バスケの試合・選手と関係ないもの（アニメ・漫画、雑談、バッシュ紹介など）
OFFTOPIC_RE = re.compile(
    r"アニメ|漫画|マンガ|スラムダンク|SLAM ?DUNK|黒子のバスケ|あひるの空|ダンク作画|声優|映画|"
    r"雑談|なんJ|バッシュ|シューズ|スニーカー|ゲーム実況|NBA ?2K|2K\d\d|ガチャ|グッズ紹介|"
    r"総合スレ|実況スレ|PR:|広告",
    re.I,
)
_JP_RE = re.compile("|".join(map(re.escape, JP_PLAYERS)))
_STAR_RE = re.compile("|".join(map(re.escape, STAR_PLAYERS)), re.I)


def matome_relevant(title):
    """まとめブログの見出しを載せるかどうか。
    国内の話題は採用。海外（NBAなど）の話題は、日本人選手か超有名選手の名前が
    入っているとき（または国内の話題と結びついているとき）だけ採用する。"""
    if OFFTOPIC_RE.search(title):
        return False
    if _JP_RE.search(title):
        return True
    if OVERSEAS_RE.search(title):
        # チーム名（キングス等）が国内クラブと紛らわしいので、国内との結びつきは明示的な語だけで見る
        return bool(_STAR_RE.search(title) or re.search(
            r"B\.?リーグ|B\.?LEAGUE|Bプレミア|B\.PREMIER|日本代表|アカツキ", title, re.I))
    return bool(RELEVANT_RE.search(title) or DOMESTIC_RE.search(title))


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _child_text(entry, *names):
    for child in entry:
        if _local(child.tag) in names:
            if _local(child.tag) == "link" and child.get("href"):
                return child.get("href")
            if child.text and child.text.strip():
                return child.text.strip()
    return ""


_robots_cache = {}


def robots_allows(url, run_left=None):
    """robots.txt で取得が禁止されていないか確かめる（読めないときは許可とみなす＝従来どおり）。
    実行全体の残り時間が無いときは確認自体をせず None を返す（取得もしない）。
    robots.txt の取得は1回だけで再試行しない。"""
    from urllib import robotparser
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots_cache:
        left = (run_left or _run_left)()
        if left < MIN_ATTEMPT:
            return None   # 予算切れ：robots.txt も読みに行かない（呼び出し側は取得しない）
        rp = robotparser.RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", headers=HEADERS, timeout=min(TIMEOUT, left))
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except Exception:  # noqa: BLE001
            rp.parse([])
        _robots_cache[base] = rp
    return _robots_cache[base].can_fetch(UA, url)


def fetch_feed_items(name, url, keep, run_left=None, pause=None, source=None):
    """RSS 1.0（RDF）/ RSS 2.0 / Atom のどれでも見出し・リンク・日付を取り出す。
    source を渡すと、記録の名前（name）とは別に、表示する出典名として使う。"""
    items = []
    run_left = run_left or _run_left
    if run_left() < MIN_ATTEMPT:
        log(f"!! {name}: 取得時間の上限に達したため取得しません")
        record(name, url, "budget", kind="BudgetExhausted")
        return items
    allowed = robots_allows(url, run_left)
    if allowed is None:
        log(f"!! {name}: 取得時間の上限に達したため robots.txt を確認できず、取得しません")
        record(name, url, "budget", kind="BudgetExhausted", note="robots.txt 未確認")
        return items
    if not allowed:
        log(f"!! {name}: robots.txt で禁止されているため取得しません")
        record(name, url, "robots")
        return items
    try:
        page = None
        page = get(url, run_left=run_left, pause=pause)
        root = ElementTree.fromstring(page.content)
    except FetchFailure as e:
        log(f"!! {name} の取得に失敗: {e}")
        record_failure(name, e)
        return items
    except ElementTree.ParseError as e:
        log(f"!! {name} のフィードを解釈できません: {e}")
        record(name, url, "parse", page.status_code, type(e).__name__, page.fetch_attempts, note=str(e))
        return items
    except Exception as e:  # noqa: BLE001
        log(f"!! {name} の処理に失敗: {e}")
        record(name, url, "other", kind=type(e).__name__, note=str(e))
        return items

    total = 0
    for entry in root.iter():
        if _local(entry.tag) not in ("item", "entry"):
            continue
        total += 1
        title = clean(_child_text(entry, "title"))
        link = _child_text(entry, "link")
        if not title or not link or not keep(title):
            continue
        raw_date = _child_text(entry, "pubDate", "date", "published", "updated")
        items.append({
            "title": title,
            "url": link,
            "source": source or name,
            "date": _parse_rfc822(raw_date) or parse_date(raw_date)
                    or datetime.now(JST).strftime("%Y-%m-%d"),
        })

    log(f"{name}: {total}件中 {len(items)}件を採用")
    record(name, url, "ok" if total else "empty", page.status_code, attempts=page.fetch_attempts,
           items=len(items), total=total)
    return items


def fetch_matome():
    items = []
    for name, url in MATOME_FEEDS:
        items += fetch_feed_items(name, url, matome_relevant)
    return items


# ------------------------------------------------- source: クラブ公式サイト

# B.PREMIER 2026-27 全26クラブ。どのクラブも公式サイトに同じ形の更新情報（/RSS.rdf、Atom）がある。
# 2026-11-07 に全クラブの robots.txt で取得が許可されていることを確認した。
# 名前は scripts/team_colors.json・順位表の正式名称と同じにする。
CLUB_FEEDS = [
    ("レバンガ北海道", "https://www.levanga.com/RSS.rdf"),
    ("仙台89ERS", "https://www.89ers.jp/RSS.rdf"),
    ("秋田ノーザンハピネッツ", "https://northern-happinets.com/RSS.rdf"),
    ("茨城ロボッツ", "https://www.ibarakirobots.win/RSS.rdf"),
    ("宇都宮ブレックス", "https://www.utsunomiyabrex.com/RSS.rdf"),
    ("群馬クレインサンダーズ", "https://g-crane-thunders.jp/RSS.rdf"),
    ("アルティーリ千葉", "https://altiri.jp/RSS.rdf"),
    ("千葉ジェッツ", "https://chibajets.jp/RSS.rdf"),
    ("アルバルク東京", "https://www.alvark-tokyo.jp/RSS.rdf"),
    ("東京サンロッカーズ", "https://www.sunrockers.jp/RSS.rdf"),
    ("川崎ブレイブサンダース", "https://kawasaki-bravethunders.com/RSS.rdf"),
    ("横浜ビー・コルセアーズ", "https://b-corsairs.com/RSS.rdf"),
    ("富山グラウジーズ", "https://grouses.jp/RSS.rdf"),
    ("信州ブレイブウォリアーズ", "https://www.b-warriors.net/RSS.rdf"),
    ("三遠ネオフェニックス", "https://www.neophoenix.jp/RSS.rdf"),
    ("シーホース三河", "https://go-seahorses.jp/RSS.rdf"),
    ("名古屋ダイヤモンドドルフィンズ", "https://www.nagoya-dolphins.jp/RSS.rdf"),
    ("滋賀レイクス", "https://shigalakes.com/RSS.rdf"),
    ("京都ハンナリーズ", "https://hannaryz.jp/RSS.rdf"),
    ("大阪エヴェッサ", "https://www.evessa.com/RSS.rdf"),
    ("神戸ストークス", "https://www.storks.jp/RSS.rdf"),
    ("島根スサノオマジック", "https://www.susanoo-m.com/RSS.rdf"),
    ("広島ドラゴンフライズ", "https://hiroshimadragonflies.com/RSS.rdf"),
    ("佐賀バルーナーズ", "https://ballooners.jp/RSS.rdf"),
    ("長崎ヴェルカ", "https://www.velca.jp/RSS.rdf"),
    ("琉球ゴールデンキングス", "https://goldenkings.jp/RSS.rdf"),
]
CLUB_SOURCE_SUFFIX = "公式"   # 表示する出典名は「千葉ジェッツ公式」
CLUB_BUDGET = 120             # クラブ公式サイトの取得に使う時間の上限（ニュースの RUN_BUDGET とは別枠）
CLUB_PAUSE = 0.5              # クラブごとに別のサイトなので、礼儀の待ちは短め
CLUB_MAX_AGE_DAYS = 14        # これより古いお知らせは載せない（初回にまとめて流れ込まないように）

# クラブのお知らせは1クラブ週10〜25件と多く、大半はチケット・グッズ・イベント。
# 選手とチームの動き（契約・けが・記録・受賞・試合日時の変更など）だけを載せる。
# 試合結果・試合レポートは当サイトの試合結果ページと、天皇杯など全クラブ共通の発表は
# B.LEAGUE公式のお知らせと重なるので載せない。
CLUB_KEEP_RE = re.compile(
    r"契約|加入|退団|移籍|獲得|満了|締結|選手登録|抹消|インジュアリーリスト|負傷|けが|ケガ|怪我|手術|"
    r"離脱|復帰|引退|就任|退任|解任|キャプテン|ヘッドコーチ|アシスタントコーチ|背番号|トレード|"
    r"達成|通算|受賞|選出|MVP|日本代表|代表活動|代表候補|オールスター|ライセンス|"
    r"中止|延期|開始時間.{0,4}変更|処分|制裁|お詫び",
    re.I,
)
CLUB_DROP_RE = re.compile(
    r"チケット|TICKET|グッズ|販売|商品|求人|募集|アルバイト|パートナー|協賛|スポンサー|スクール|"
    r"クリニック|ファンクラブ|FANCLUB|6TH MAN|会員|イベント|グルメ|ふるさと納税|ゲスト|来場|観戦|"
    r"プレゼント|キャンペーン|ポイント|参加レポート|まつり|祭|フェスティバル|アカデミー|"
    r"U-?1\d|ユース|チア|トライアウト|マッチデー|企画席|シート|ギフト|総選挙|投票|実施のお知らせ|"
    r"presented by|サプライヤー|提携|"
    r"_\d{4,}|未定$",   # 試合ごとの自動ページ（例「天皇杯_270106 vs 未定」）
    re.I,
)

# 茨城ロボッツの更新情報には、トップの画像だけの項目が、開けない URL（404）で入っている（12/30 確認）
CLUB_DEAD_URL_RE = re.compile(r"ibarakirobots\.win/school/cheer-school/id=")


def club_relevant(title):
    """クラブ公式のお知らせを載せるかどうか（選手とチームの動きだけ）。"""
    return bool(CLUB_KEEP_RE.search(title)) and not CLUB_DROP_RE.search(title)


def fetch_club_news(today=None, feeds=None):
    """全クラブ公式サイトの更新情報から、選手とチームの動きの見出し・URL・日付だけを集める。
    ニュース・まとめ・順位表とは別の時間予算（CLUB_BUDGET）で動き、上限に達したら残りは次回に回す。
    日付が未来（サイト上で固定表示しているページ）と、CLUB_MAX_AGE_DAYS より古いものは載せない。"""
    today = today or datetime.now(JST).strftime("%Y-%m-%d")
    oldest = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=CLUB_MAX_AGE_DAYS)).strftime("%Y-%m-%d")
    started = _clock()

    def left():
        return CLUB_BUDGET - (_clock() - started)

    items, seen = [], set()
    for club, url in feeds or CLUB_FEEDS:
        source = club + CLUB_SOURCE_SUFFIX
        for it in fetch_feed_items(source, url, club_relevant, run_left=left, pause=CLUB_PAUSE, source=source):
            key = (club, it["title"])
            if not (oldest <= it["date"] <= today) or key in seen or CLUB_DEAD_URL_RE.search(it["url"]):
                continue
            seen.add(key)
            it["club"] = club
            items.append(it)
    log(f"クラブ公式: {len(items)}件")
    return items


# -------------------------------------------------------- source: standings

STANDINGS_URL = "https://www.bleague.jp/standings/"
# B.ONE・B.NEXT の順位表（12/29 固定ページ standings-one-next.html 用）。タブの番号はリーグと同じ
# 最後の数字は 2026-27 の形（地区の数・クラブの数）。合わない表は別のリーグか欠けた表とみて使わない。シーズンが変わったら直す
LOWER_LEAGUES = (("B1", "B.ONE", STANDINGS_URL + "?tab=2", (5, 25)), ("BN", "B.NEXT", STANDINGS_URL + "?tab=3", (1, 4)))
COLUMNS = ["rank", "team", "w", "l", "pct", "gb", "pf", "pa", "diff"]


def team_name(link):
    """
    クラブ名セルは「順位バッジ・正式名称・略称」が連結されている
    （例: "7 千葉ジェッツ千葉J"）。区切って最長の要素を正式名称とみなす。
    """
    parts = [clean(p) for p in link.get_text("|", strip=True).split("|")]
    parts = [p for p in parts if p and not p.isdigit()]
    if not parts:
        return clean(link.get_text(" ", strip=True))
    return max(parts, key=len)


def fetch_standings(url=STANDINGS_URL, label="順位表"):
    """順位表ページから地区ごとのテーブルを抜き出す。"""
    result = {
        "updated": datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        "source": url,
        "groups": [],
        "started": False,
    }
    try:
        page = get(url)
        soup = BeautifulSoup(page.text, "html.parser")
    except FetchFailure as e:
        log(f"!! {label}の取得に失敗: {e}")
        record_failure(label, e)
        return None
    except Exception as e:  # noqa: BLE001
        log(f"!! {label}の処理に失敗: {e}")
        record(label, url, "other", kind=type(e).__name__, note=str(e))
        return None

    for table in soup.find_all("table"):
        # 直前の見出し（東地区 / 西地区 など）を探す
        heading = ""
        for prev in table.find_all_previous(["h2", "h3", "h4"], limit=3):
            text = clean(prev.get_text())
            if "地区" in text or "カンファレンス" in text or "リーグ" in text:
                heading = text
                break

        rows = []
        for tr in table.find_all("tr"):
            cells = tr.find_all(["td", "th"])
            if len(cells) < 4:
                continue
            link = tr.find("a", href=re.compile(r"club_detail"))
            if not link:
                continue  # ヘッダー行など

            values = [clean(c.get_text(" ", strip=True)) for c in cells]
            row = dict(zip(COLUMNS, values[:len(COLUMNS)]))
            row["team"] = team_name(link)
            rows.append(row)

        if rows:
            result["groups"].append({"name": heading or label, "rows": rows})

    result["started"] = any(
        row.get("w") not in ("-", "", None)
        for g in result["groups"] for row in g["rows"]
    )
    log(f"{label}: {len(result['groups'])}グループ / 開幕済={result['started']}")
    record(label, url, "ok" if result["groups"] else "parse", page.status_code,
           attempts=page.fetch_attempts,
           items=sum(len(g["rows"]) for g in result["groups"]),
           note="" if result["groups"] else "順位表のテーブルが見つからない")
    return result if result["groups"] else None


def games_played(standings):
    """1試合でも終わっているか（全クラブ「-」や0勝0敗は開幕前）。"""
    return any(str(row.get(k) or "").isdigit() and int(row[k]) > 0
               for g in standings["groups"] for row in g["rows"] for k in ("w", "l"))


def fetch_lower_standings(previous=None, premier=()):
    """B.ONE・B.NEXT の順位表。取れなかった・形が合わないリーグは前回の表と取得時刻を残す。
    premier（B.PREMIER のクラブ名）が混ざっていたら、公式が別のリーグの表を返したとみて使わない。"""
    leagues = dict((previous or {}).get("leagues") or {})
    changed = False
    for key, name, url, shape in LOWER_LEAGUES:
        got = fetch_standings(url, name + " 順位表")
        if not got:
            continue
        teams = [row["team"] for g in got["groups"] for row in g["rows"]]
        played = games_played(got)
        problem = ""
        if (len(got["groups"]), len(set(teams))) != shape or len(teams) != shape[1]:
            problem = f"地区とクラブの数が合わない（{len(got['groups'])}地区・{len(teams)}クラブ）"
        elif set(teams) & set(premier):
            problem = "B.PREMIER のクラブがある"
        elif not played and (leagues.get(key) or {}).get("started"):
            problem = "開幕後なのに勝敗がない"
        if problem:
            log(f"!! {name} 順位表を使いません: {problem}")
            record(name + " 順位表", url, "parse", note=problem)
            continue
        leagues[key] = dict(got, name=name, started=played)
        changed = True
    return {"leagues": leagues} if changed else None


# --------------------------------------------------------------------- main

def merge_news(existing, incoming, limit=MAX_NEWS):
    """URLをキーに統合し、初出時刻を保持したまま新しい順に並べる。"""
    now = datetime.now(JST).isoformat(timespec="seconds")
    by_url = {item["url"]: item for item in existing}
    added = 0

    for item in incoming:
        if item["url"] in by_url:
            by_url[item["url"]].update({
                "title": item["title"],
                "date": item["date"],
                "source": item["source"],
            })
            continue
        item["first_seen"] = now
        item["category"] = categorise(item["title"])
        item["category_label"] = CATEGORY_LABEL[item["category"]]
        by_url[item["url"]] = item
        added += 1

    merged = sorted(
        by_url.values(),
        key=lambda x: (x.get("date", ""), x.get("first_seen", "")),
        reverse=True,
    )
    log(f"新規 {added}件 / 合計 {len(merged)}件")
    return merged[:limit], added


def main():
    incoming = fetch_bleague_news()
    for name, url in RSS_FEEDS:
        incoming += fetch_rss(name, url)

    if not incoming:
        # 全滅は成功扱いにしない（exit 1）。既存データは書き換えない。
        news = [e for e in REPORT if e["source"] in ["B.LEAGUE公式"] + [n for n, _ in RSS_FEEDS]]
        log("!! すべてのニュース取得元から見出しを得られなかったため、既存データを維持して終了します："
            + "、".join(f"{e['source']}={e['category']}" + (f"(HTTP {e['http_status']})" if e['category'] == 'http' else "")
                       for e in news))
        annotate()
        print("::error::News fetch failed for every source; existing data retained", flush=True)
        return 1

    news_path = os.path.join(DATA_DIR, "news.json")
    existing = load_json(news_path, [])
    merged, added = merge_news(existing, incoming)
    save_json(news_path, merged)

    # まとめブログの新着見出し（失敗しても既存データを維持）
    matome_in = fetch_matome()
    if matome_in:
        matome_path = os.path.join(DATA_DIR, "matome.json")
        merged_m, _ = merge_news(load_json(matome_path, []), matome_in, limit=MAX_MATOME)
        save_json(matome_path, merged_m)
    else:
        log("まとめブログは取得できなかったため、既存データを維持します")

    standings = fetch_standings()
    if standings:
        save_json(os.path.join(DATA_DIR, "standings.json"), standings)
    else:
        log("順位表は取得できなかったため、既存データを維持します")

    lower_path = os.path.join(DATA_DIR, "standings-lower.json")
    premier = {row["team"] for g in load_json(os.path.join(DATA_DIR, "standings.json"), {}).get("groups", [])
               for row in g["rows"]}
    lower = fetch_lower_standings(load_json(lower_path, {}), premier)
    if lower:
        save_json(lower_path, lower)
    else:
        log("B.ONE・B.NEXT の順位表は取得できなかったため、既存データを維持します")

    # クラブ公式サイトのお知らせ（別枠の時間予算。ニュース・まとめ・順位表の取得のあとに行う）
    club_in = fetch_club_news()
    if club_in:
        merged, club_added = merge_news(load_json(news_path, []), club_in)
        save_json(news_path, merged)
        added += club_added
    else:
        log("クラブ公式のお知らせは新しく載せるものが無いため、既存データを維持します")

    # 貢献度ランキング（stats）はここでは作らない。保存済みの確定結果から
    # update_match_features.py / update_results.py の後で集計する（ニュース取得の成否と無関係）。

    annotate()
    log(f"完了（新規 {added}件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
