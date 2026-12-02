#!/usr/bin/env python3
"""記事を作った時に1回だけ、サムネの依頼を積む（MINI-8、本人 10/26「サムネは記事を作成する時のみ。巡回は必要ない」）。

記事を作るのは GitHub Actions（update.yml・results.yml など）で、どれも最後に build.py を通る。build.py の最後で
この record() を呼び、まだ依頼の台帳 data/thumbs/requests.json に無い記事だけを「作成イベント」として1件積む。

- 記事1本につき1回きり。作成イベントIDは記事のパスから決まるので、同じ記事の本文更新・取得時刻・閲覧数・
  画像の差し替え・再実行では、新しい依頼は増えない。
- 例外：毎日の記事（article-daily-*）は、記事ルーティンが本文を書き換えた時に作り直しを1件積む（本人 10/30「C」）。
  画像の文字（「19時更新時点」など）が古くなるため。1記事あたり REDO_MAX 回まで。閲覧数・広告だけの変化では
  積まない（stable_fingerprint で比べる）。試合の記事は数分おきに変わるので本文では作り直さず、見出しが変わった時
  （試合前の「ベスト5」が試合後に「試合結果」になる等）だけ作り直す。
- 依頼には、固定版の HTML（Git の blob SHA で GitHub から取り出せる）と、生成側と同じ定義の本文指紋を記録する。
  文章（TXT）は生成側が同じ HTML から作る。
- この台帳が main へ push されると、GitHub の Webhook が Tailscale Funnel 経由で Mac mini の受け口
  （mac/thumb-hook/hook_receiver.py）へ知らせ、作業役（thumb_worker.py）がその場で thumbnail_queue.py requests →
  codex exec → ready → 送信を行う（本人 10/27 選択）。定期巡回は使わない。
- data/thumbs/config.json の enabled が true の時だけ動く。
- 基準（baseline＝作らない記事）は、有効にする時に1回だけ init で確定させる（python scripts/thumb_requests.py --init）。
  enabled=true にするのと同じコミットで、記事を作る更新より前に実行する。台帳が無いうちは record() は何も積まない
  （有効化した直後の更新で作られた新しい記事を、基準に取り込んで取りこぼさないため）。
"""
import hashlib
import json
import os
import re
from html.parser import HTMLParser
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

try:
    from . import thumb_auto
except ImportError:
    import thumb_auto

REQUESTS = 'data/thumbs/requests.json'
JST = ZoneInfo('Asia/Tokyo')
START = '20261025'                      # 生成側 thumbnail_queue.py の START と同じ（それより前の記事は対象外）
ARTICLE = re.compile(r'article-[A-Za-z0-9_-]*?(\d{8})\.html')
REDO = re.compile(r'article-daily-\d{8}\.html')
REDO_MAX = 3
# 古い記事（START より前・日付の無い記事）のサムネ（本人 12/03「サムネ作れるなら作っといて」）。
# ChatGPT の枠を使いすぎないよう、1日（日本時間）に OLD_PER_DAY 本まで依頼を積む。新しい日付の記事から順に。
# data/thumbs/config.json の old_per_day で変えられる（0 で新しく積むのが止まる）。
# 全部止めるときは両側を0にする：ここの old_per_day と、Mac mini の生成側 thumbnail_queue.py の OLD_PER_DAY_MAX
# （生成側も1日5本までしか受け取らない。受け取らなかった依頼は台帳に残り、戻せば続きから作る）。
# 台帳の old の行は消さない・書き換えない（1日の本数はその行の recorded_at で数える）。生成に失敗した依頼は
# 生成側で pending のまま残り、次の回にやり直す。
# 対象は、record() の本来の流れ（ARTICLE に合い、日付が START 以後）に入らない記事すべて。日付の後ろに連番が付いた
# 記事（article-daily-20261013-2.html など）は ARTICLE に合わないので、日付が START 以後でもこちらで扱う。
# 並びは名前の日付の新しい順なので、START 以後の連番付き記事が先に来る（日付の無い記事は最後）。
# これらの記事には記事ジョブが作った仮の絵（thumb-*.svg）が出ている。自動サムネ（AI画像）が届けば thumb_auto が置き換える。
# 依頼を積むのは環境変数 THUMB_OLD_REQUESTS=1 の時だけ（update.yml の site-update の列だけ。同時に別の工程が
# 古い台帳から積んで5本を超えないように）。同じ日の内容は毎回同じになる（記録時刻はその日の0時）。
OLD = re.compile(r'article-[A-Za-z0-9_-]+\.html')
OLD_DATE = re.compile(r'article-[A-Za-z0-9_-]*?(\d{8})(?:-\d+)?\.html')
OLD_PER_DAY = 5
OLD_ENV = 'THUMB_OLD_REQUESTS'
# 試合の記事（日付記事とその旧URL）。見出しに加えて「その日の全試合の結果と当日TOP3が揃った」時に1回作り直す
# （11/4：19:54の「確定待ち」の画像が、全試合確定・EFF表の掲載後も残った。見出しは途中から変わらないため）。
GAME_DAY = re.compile(r'article-(?:games|results-one-next)-(\d{8})\.html')


def event_id(path, revision=0, stable=''):
    """作成イベントは記事のパスだけ、作り直し（revision 1〜）は本文の版も入れて決める。"""
    key = 'create\0' + path if not revision else f'update\0{path}\0{revision}\0{stable}'
    return hashlib.sha256(key.encode()).hexdigest()[:20]


def _title(raw):
    return thumb_auto._h1_text(raw.decode('utf-8', 'replace'))


def _final(game):
    """結果側（preview_data.is_verified_final）と同じ確定条件。"""
    return (game.get('status') not in ('cancelled', 'postponed') and game.get('ended') is True
            and game.get('fixed') is True and bool(game.get('source'))
            and all(type(game.get(k)) is int and game[k] >= 0 for k in ('home_score', 'away_score')))


def settled(root, name):
    """試合の記事の日が「全試合の結果と当日TOP3が揃った」か。試合の記事でなければ None。
    保存データ（data/match_articles/article-games-YYYYMMDD.json）だけを見る。読めなければ False。"""
    m = GAME_DAY.fullmatch(name)
    if not m:
        return None
    saved = thumb_auto.load_json(Path(root) / 'data/match_articles' / f'article-games-{m[1]}.json', None)
    if not isinstance(saved, dict):
        return False
    live = [g for g in saved.get('games', []) if g.get('status') not in ('cancelled', 'postponed')]
    if not live or not all(_final(g) for g in live):
        return False
    leagues = (saved.get('game_day_rankings') or {}).get('leagues') or {}
    return all(isinstance(leagues.get(g.get('competition')), dict) and 'error' not in leagues[g.get('competition')]
               for g in live)


def _entry(article, raw, kind, stamp, date, revision=0, root=None):
    stable = thumb_auto.stable_fingerprint(raw)
    entry = dict(event_id=event_id(article.name, revision, stable), article_path=article.name,
                 article_url=thumb_auto.SITE + article.name, target_date=date,
                 source_blob_sha=thumb_auto.blob_sha(raw),
                 editorial_fingerprint=thumb_auto.editorial_fingerprint(raw),
                 stable_fingerprint=stable, title=_title(raw), status=kind, recorded_at=stamp)
    done = settled(root or article.parent, article.name)
    if done is not None:
        entry['settled'] = done
    if revision:
        entry['revision'] = revision
    return entry


def _articles(root):
    for article in sorted(Path(root).glob('article-*.html')):
        m = ARTICLE.fullmatch(article.name)
        if m and m[1] >= START:
            yield article, m[1]


def init(root, now=None):
    """有効化の時に1回だけ：その時点の既存記事をすべて基準（作らない）として台帳を作る。既にあれば何もしない。"""
    root = Path(root)
    target = root / REQUESTS
    if target.exists():
        return {'created': False, 'baseline': []}
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    events = {a.name: _entry(a, a.read_bytes(), 'baseline', stamp, d) for a, d in _articles(root)}
    thumb_auto.save_json(target, {'version': 1, 'baseline_at': stamp, 'events': events})
    return {'created': True, 'baseline': sorted(events)}


def record(root, now=None):
    """新しく現れた記事の依頼と、毎日の記事の作り直しを積む。戻り値：{'enabled', 'initialized', 'baseline', 'requested'}。
    台帳が無い（init 前）なら何もしない。"""
    root = Path(root)
    result = {'enabled': thumb_auto.enabled(root), 'initialized': False, 'baseline': [], 'requested': []}
    if not result['enabled']:
        return result
    target = root / REQUESTS
    data = thumb_auto.load_json(target, None)
    if not isinstance(data, dict):
        return result
    result['initialized'] = True
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    events = data.setdefault('events', {})
    changed = False
    for article, date in _articles(root):
        old = events.get(article.name)
        if old is None:
            events[article.name] = _entry(article, article.read_bytes(), 'requested', stamp, date)
            result['requested'].append(article.name)
            continue
        if old.get('status') != 'requested':
            continue
        raw = article.read_bytes()
        stable, title = thumb_auto.stable_fingerprint(raw), _title(raw)
        if not old.get('stable_fingerprint') or 'title' not in old:     # 作り直しを入れる前の依頼：いまの版を基準にするだけ
            old.update(stable_fingerprint=stable, title=title)
            changed = True
            continue
        rewritten = old['stable_fingerprint'] != stable if REDO.fullmatch(article.name) else old['title'] != title
        now_settled = settled(root, article.name)
        if now_settled and 'settled' in old and not old['settled']:
            rewritten = True      # 依頼の時は確定待ち → いま全試合確定・TOP3あり（画像の「確定待ち」が古くなった）
        elif now_settled is not None and 'settled' not in old:
            old['settled'] = now_settled          # この項目を入れる前の依頼：いまの状態を基準にするだけ
            changed = True
        if rewritten and old.get('revision', 0) < REDO_MAX:
            events[article.name] = _entry(article, raw, 'requested', stamp, date, old.get('revision', 0) + 1)
            result['requested'].append(article.name)
    old = old_articles(root, data, now)
    result['old'] = old
    if result['requested'] or changed or old:
        thumb_auto.save_json(target, data)
    return result


def _jst_day(stamp):
    try:
        moment = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return ''
    return moment.astimezone(JST).strftime('%Y%m%d') if moment.tzinfo else ''


class _RefreshFinder(HTMLParser):
    """<meta http-equiv="refresh"> を、属性の値そのもので探す（data-http-equiv や refresh-extra は転送ではない）。"""
    found = False

    def handle_starttag(self, tag, attrs):
        if tag == 'meta' and any(k == 'http-equiv' and (v or '').strip().lower() == 'refresh' for k, v in attrs):
            self.found = True

    handle_startendtag = handle_starttag


def _is_refresh(html):
    finder = _RefreshFinder(convert_charrefs=True)
    finder.feed(html)
    finder.close()
    return finder.found


def old_articles(root, data, now=None):
    """古い記事（START より前・日付の無い記事）で、画像も依頼も無いものを、1日 OLD_PER_DAY 本まで依頼に積む。
    data（台帳）を書き換えて、積んだ記事の名前を返す（保存は呼び出し側）。"""
    if os.environ.get(OLD_ENV) != '1':
        return []
    root = Path(root)
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)      # tz の無い時刻は UTC とみなす（数え漏れで毎回積まないため）
    config = thumb_auto.load_json(root / thumb_auto.CONFIG, {})
    per_day = config.get('old_per_day', OLD_PER_DAY) if isinstance(config, dict) else OLD_PER_DAY
    if type(per_day) is not int or per_day <= 0:
        return []
    events = data.setdefault('events', {})
    today = moment.astimezone(JST).strftime('%Y%m%d')
    room = per_day - sum(1 for e in events.values()
                         if isinstance(e, dict) and e.get('old') is True and _jst_day(e.get('recorded_at')) == today)
    if room <= 0:
        return []
    entries = thumb_auto.registry(root)['entries']
    todo = []
    for article in Path(root).glob('article-*.html'):
        name = article.name
        if not OLD.fullmatch(name) or name in events:
            continue
        m = ARTICLE.fullmatch(name)
        if m and m[1] >= START:
            continue                      # 新しい記事は record() の本来の流れで扱う
        entry = entries.get(name)
        if entry and not entry.get('retired'):
            continue                      # もう画像がある
        if _is_refresh(article.read_text(encoding='utf-8', errors='replace')):
            continue                      # 転送だけのページ
        d = OLD_DATE.fullmatch(name)
        todo.append((d[1] if d else '', name, article))
    todo.sort(key=lambda t: (t[0], t[1]), reverse=True)       # 日付の新しい順、日付の無い記事は最後
    stamp = datetime.strptime(today, '%Y%m%d').replace(tzinfo=JST).isoformat()     # その日の0時（毎回同じ内容）
    added = []
    for date, name, article in todo[:room]:
        entry = _entry(article, article.read_bytes(), 'requested', stamp, date or today)
        entry['old'] = True
        events[name] = entry
        added.append(name)
    return added


def backfill(root, now=None):
    """基準（作らない）にした記事のうち、いま画像が出ていないものを依頼に変える（本人 10/30「まとめて作って」）。
    1回だけ手で実行する。作成イベントIDは基準の時と同じで、生成側は基準を受領していないので新しい依頼になる。"""
    root = Path(root)
    target = root / REQUESTS
    data = thumb_auto.load_json(target, None)
    if not thumb_auto.enabled(root) or not isinstance(data, dict):
        return {'requested': []}
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    entries = thumb_auto.registry(root)['entries']
    requested = []
    for article, date in _articles(root):
        old = data.get('events', {}).get(article.name)
        if not old or old.get('status') != 'baseline':
            continue
        raw = article.read_bytes()
        entry = entries.get(article.name)
        if entry and not entry.get('retired') and entry.get('title') == _title(raw):
            continue
        data['events'][article.name] = _entry(article, raw, 'requested', stamp, date)
        requested.append(article.name)
    if requested:
        thumb_auto.save_json(target, data)
    return {'requested': requested}


def redo(root, names, now=None):
    """指定の記事を、いまの版で依頼し直す。生成中に記事が変わって生成側で止まった時に手で実行する（10/30）。"""
    root = Path(root)
    target = root / REQUESTS
    data = thumb_auto.load_json(target, None)
    if not thumb_auto.enabled(root) or not isinstance(data, dict):
        return {'requested': []}
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    requested = []
    for article, date in _articles(root):
        old = data.get('events', {}).get(article.name)
        if article.name in names and old:
            data['events'][article.name] = _entry(article, article.read_bytes(), 'requested', stamp, date,
                                                  old.get('revision', 0) + 1)
            requested.append(article.name)
    if requested:
        thumb_auto.save_json(target, data)
    return {'requested': requested}


if __name__ == '__main__':
    import sys
    root = Path(__file__).resolve().parent.parent
    args = sys.argv[1:]
    if args[:1] == ['--redo']:
        print(json.dumps(redo(root, args[1:]), ensure_ascii=False))
    else:
        action = init if '--init' in args else backfill if '--backfill' in args else record
        print(json.dumps(action(root), ensure_ascii=False))
