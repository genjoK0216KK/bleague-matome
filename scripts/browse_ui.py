"""Compact, source-backed entrances to dated games."""
import json
from pathlib import Path
from datetime import datetime, timedelta
from html import escape
try:
    from . import preview_data, official_data, next_preview, result_status
except ImportError:
    import preview_data, official_data, next_preview, result_status
try:
    from .club_color import club_attr
except ImportError:
    from club_color import club_attr


def summaries(root, now=None):
    now = now or datetime.now(preview_data.JST)
    rows = []
    for path in Path(root, 'data/match_articles').glob('article-games-*.json'):
        row = json.loads(path.read_text())
        release = datetime.fromisoformat(row['date']).replace(tzinfo=preview_data.JST)-timedelta(hours=1)
        if now >= release:
            fetch = result_status.failed(root, row['date'])
            if fetch:
                row = dict(row, fetch_status=fetch)
            rows.append(row)
    return sorted(rows, key=lambda r:r['date'], reverse=True)


def match_row(game, date, now=None, fetch_failed=False):
    now = now or datetime.now(preview_data.JST)
    win = ''
    if preview_data.is_verified_final(game):
        value = f"{game['home_score']} – {game['away_score']}"
        state = final_state(game)
        hs, as_ = game.get('home_score'), game.get('away_score')
        if isinstance(hs, int) and isinstance(as_, int) and hs != as_:
            win = 'home' if hs > as_ else 'away'  # 確定した試合だけ、勝ったチームに印（見た目の強調用）
    else:
        value = '—'
        state = result_status.game_state(game, now, preview_data.is_verified_final)
        if fetch_failed and game.get('status') not in ('cancelled', 'postponed'):
            state += '・取得失敗'
    cls = 'match-row pending' if value == '—' else 'match-row'
    score = '<strong>' + escape(value) + '</strong>'
    label = escape(state)
    if ' 試合前' in state:
        clock, status = state.split(' ', 1)
        label = '<time>' + escape(clock) + '</time> ' + escape(status) + ' ' + score
        score = ''
    return ('<a class="'+cls+'" href="article-games-'+date.replace('-','')+'.html">'
            + team_cell(game.get('home'), win == 'home') + score
            + team_cell(game.get('away'), win == 'away') + '<small>'+label+'</small></a>')


def team_cell(name, won):
    # 勝ったチームには「勝利」の札を付ける（色と下線だけだとリンクと見分けにくいため。チャッピー画面検品 12/15）
    text = escape(name or '未確認')
    club = club_attr(name)  # チーム色の短い線（12/17 color.css）
    return ('<span class="is-win"'+club+'>'+text+' <b class="win-mark">勝利</b></span>') if won else '<span'+club+'>'+text+'</span>'


def fetch_note(row):
    fetch = row.get('fetch_status')
    if not fetch:
        return ''
    return ('<p class="note fetch-failed">公式サイトから最新の結果を取得できていません（'
            + escape(fetch.get('failing_since') or '時刻不明') + ' から）。' + result_status.times_text(fetch) + '</p>')


BOARD_LIMIT = 3


def final_state(game):
    # 公式の選手別合計。5人×40分、延長ごとに5人×5分。秒の丸め以外の不一致は表示しない。
    periods = game.get('overtime') or game.get('ot')
    if not periods and game.get('competition') in official_data.LEAGUES:
        totals = {}
        for player in game.get('players') or ():
            if player.get('Category') != 1 or player.get('PeriodCategory') != 18:
                continue
            clock = player.get('PlayTime')
            if not clock:
                continue
            try:
                minutes, seconds = map(int, clock.split(':'))
            except (AttributeError, ValueError):
                return '終了'
            team = str(player.get('TeamID'))
            totals[team] = totals.get(team, 0) + minutes * 60 + seconds
        if len(totals) == 2 and all(str(game.get(side+'_id')) in totals for side in ('home','away')):
            count = round((min(totals.values()) - 12000) / 1500)
            if count > 0 and all(abs(t - 12000 - count * 1500) <= 5 for t in totals.values()):
                periods = count
    if not periods:
        return '終了'
    return (str(periods) if type(periods) is int and periods > 1 else '') + '延長終了'


def league_name(key):
    return official_data.LEAGUES[key][3] if key in official_data.LEAGUES else (key or '大会未確認')


def finals(row):
    def start(game):
        return datetime.fromisoformat(game['starts_at']).timestamp() if game.get('starts_at') else 0
    return sorted((g for g in row['games'] if preview_data.is_verified_final(g)), key=start, reverse=True)


def latest_result(rows, now):
    return next((r for r in rows if r['date'] <= now.date().isoformat() and finals(r)), None)


def scoreboard(games, date, show_league=False):
    cards = []
    for g in games:
        if len(cards) == BOARD_LIMIT:
            break
        if not preview_data.is_verified_final(g):
            continue
        def side(team, other):
            name = g.get(team) or '未確認'
            score = g[team + '_score']
            badge = '<b>勝利</b>' if score > g[other + '_score'] else ''
            return (f'<span class="team"{club_attr(name)}><span>{escape(name)}</span>'
                    f'<strong>{score}</strong>{badge}</span>')
        league = escape(league_name(g.get('competition')))
        label = f'<span class="competition">{league}</span>' if show_league else ''
        state = final_state(g)
        overtime = ' class="overtime"' if state != '終了' else ''
        cards.append('<a class="match" href="article-games-' + date.replace('-', '') + '.html">'
                     + side('home', 'away') + f'<small{overtime}>{state}</small>'
                     + side('away', 'home') + label + '</a>')
    return '<div class="scoreboard">' + ''.join(cards) + '</div>' if cards else ''


def day_body(row, limit=None, now=None, featured=False):
    body = fetch_note(row)
    failed = bool(row.get('fetch_status'))
    selected = finals(row)[:BOARD_LIMIT] if featured else []
    leagues = dict.fromkeys([*official_data.LEAGUES, *(g.get('competition') for g in row['games'])])
    for league in leagues:
        games = [g for g in row['games'] if g.get('competition') == league]
        name = escape(league_name(league))
        count = f' <small>全{len(games)}試合</small>' if limit and len(games) > limit else ''
        body += f'<h3 class="league-heading">{name}{count}</h3>'
        if not games:
            status = 'リーグ戦なし' if row.get('schedule_complete', {}).get(league) else '日程未確認'
            body += f'<p class="empty-games">{status}</p>'
            continue
        body += scoreboard([g for g in selected if g.get('competition') == league], row['date'])
        rest = [g for g in games[:limit] if g not in selected]
        body += ''.join(match_row(g, row['date'], now, failed) for g in rest)
    return body


def results(root, now=None, rows=None):
    now = now or datetime.now(preview_data.JST)
    rows = summaries(root, now) if rows is None else rows
    if not rows:
        return '<p>試合情報は確認中です。</p>'
    recent = latest_result(rows, now)
    active = next((r for r in rows if r['date'] == now.date().isoformat() and any(
        not preview_data.is_verified_final(g) and g.get('starts_at')
        and datetime.fromisoformat(g['starts_at']) <= now
        and g.get('status') not in ('cancelled', 'postponed') for g in r['games'])), None)
    today = next((r for r in rows if r['date'] == now.date().isoformat()), None)
    default = (active or recent or today or rows[0])['date']
    body = '<section class="date-browser" data-default="day-'+default+'"><nav class="date-chips" aria-label="試合日">'
    def chip(r):
        return '<a href="#day-'+r['date']+'">'+r['date'][5:].replace('-','/')+'</a>'
    body += ''.join(chip(r) for r in rows[:7])
    if len(rows) > 7:
        body += (f'<details class="date-more"><summary aria-label="ほかの日付を選ぶ（{len(rows)-7}日）">'
                 '他の日付</summary><div class="date-more-list">' + ''.join(chip(r) for r in rows[7:]) + '</div></details>')
    body += '</nav>'
    for row in rows:
        date = row['date']
        body += (f'<section class="date-panel" id="day-{date}" tabindex="-1"><h2>{date} の試合</h2>'
                 + day_body(row, now=now, featured=row is recent)
                 + '<a class="day-detail" href="article-games-'+date.replace('-','')+'.html">この日の結果・選手ランキング ›</a></section>')
    return body+'</section>'


def home(root, now=None):
    now = now or datetime.now(preview_data.JST)
    rows = summaries(root, now)
    today = next((r for r in rows if r['date']==now.date().isoformat()), None)
    preview=next_preview.load(root,now)
    body='<section class="home-preview preview-heading"'+(' data-preview-valid-until="'+next_preview.valid_until(preview).isoformat()+'"' if preview else '')+'><p class="phase-label">試合前 ／ 今季平均 EFF</p><h2>'+next_preview.TITLE+'</h2>'
    if preview:
        body+='<p class="fixture-date">'+('確認できた次の開催日' if preview.get('errors') else '次の開催日')+' <strong>'+preview['date']+'</strong></p>'
        body+='<p>'+escape(' ／ '.join(official_data.LEAGUES[k][3] for k in official_data.LEAGUES if any(g['competition']==k for g in preview['games'])))+'</p>'
    else: body+='<p>次の開催日・登録選手を確認中</p>'
    body+='<a class="primary-action" href="next-games.html">ベスト5・サブ5を見る →</a></section>'
    return body+'<script src="next-preview.js?v=20270102-3" defer></script>'+home_games(root, now, rows)


PENDING_DAYS = 3  # same window as the results refresh (update_results.LOOKBACK_DAYS)


def pending_past(rows, now):
    """Past dates whose results are not all official yet stay visible after midnight."""
    today = now.date()
    out = ''
    for row in rows:
        day = datetime.fromisoformat(row['date']).date()
        if not (0 < (today - day).days <= PENDING_DAYS):
            continue
        waiting = [g for g in row['games'] if not preview_data.is_verified_final(g)
                   and g.get('status') not in ('cancelled', 'postponed')]
        if not waiting:
            continue
        label = row['date'][5:].replace('-', '/')
        state = '公式サイトから取得できていません' if row.get('fetch_status') else '公式記録の確定待ちです'
        out += ('<p class="pending-past">' + label + ' の ' + str(len(waiting)) + ' 試合は' + state + '。'
                '<a class="day-detail" href="article-games-' + row['date'].replace('-', '') + '.html">'
                + label + ' の試合を見る ›</a></p>')
    return out


def home_games(root, now=None, rows=None):
    """トップの「今日の試合・直近の結果」（補助導線）。"""
    now = now or datetime.now(preview_data.JST)
    rows = summaries(root, now) if rows is None else rows
    today = next((r for r in rows if r['date']==now.date().isoformat()), None)
    body=''
    has_results = today and any(preview_data.is_verified_final(g) for g in today['games'])
    phase = '試合結果 ／ 当日の EFF' if has_results else ('試合予定 ／ 開始時刻' if today and today['games'] else '試合日程 ／ 確認状況')
    body+='<section class="home-games" id="games"><p class="phase-label result-label">'+phase+'</p><h2>今日の試合 <small>'+now.strftime('%m/%d')+'</small></h2>'
    if today and today['games'] and (Path(root)/('article-games-'+today['date'].replace('-','')+'.html')).exists():
        href='article-games-'+today['date'].replace('-','')+'.html'
        body += '<nav class="quick-actions" aria-label="今日の試合の見方"><a href="'+href+'#daily-results">全'+str(len(today['games']))+'試合を見る →</a>'
        if any(v.get('positions') for v in today.get('game_day_rankings',{}).get('leagues',{}).values()):
            body+='<a href="'+href+'#game-eff">当日のEFF・TOP3 →</a>'
        body+='</nav>'
    body += day_body(today,2,now) if today else '<p>今日の試合情報は確認中です。</p>'
    body += pending_past(rows, now)
    recent = next((r for r in rows if r['date']<=now.date().isoformat() and any(preview_data.is_verified_final(g) for g in r['games'])),None)
    if recent:
        body += '<h3>直近の結果 <small>'+recent['date'][5:]+'</small></h3>'
        if any(v.get('positions') for v in recent.get('game_day_rankings',{}).get('leagues',{}).values()):body+='<a class="day-detail" href="article-games-'+recent['date'].replace('-','')+'.html#game-eff">この日のEFF・TOP3 →</a>'
        body += ''.join(match_row(g,recent['date'],now) for g in [g for g in recent['games'] if preview_data.is_verified_final(g)][:2])
    return body+'<a class="day-detail" href="cat-kekka.html">すべての試合・日付を選ぶ ›</a></section>'
