"""検索で探しに来る人向けの固定ページ3つ（12/21・12/28 SEO 係の候補 → 木村さん「進めて」「3つとも」）。

- standings.html … 「Bリーグ 順位表」。data/standings.json（公式順位表を毎日取得）から作る。
- standings-one-next.html … 「Bワン・Bネクスト 順位表」。data/standings-lower.json（同じく毎日取得）から作る。
- results.html  … 「Bリーグ 試合結果 速報」。data/match_articles/article-games-*.json（試合後に
  公式の結果を確かめて保存）から作る。

どれも build.py が毎回作り直す（試合結果は results.yml → update_results.py → build.py の流れで
試合後にも作り直される）。データに無いことは書かない。取れていないときは「確認中」と出す。
"""
import json
from datetime import datetime
from html import escape
from pathlib import Path

try:
    from . import browse_ui, preview_data, stats
    from .club_color import club_attr
except ImportError:
    import browse_ui
    import preview_data
    import stats
    from club_color import club_attr

STANDINGS_URL = 'https://www.bleague.jp/standings/'
SCHEDULE_URL = 'https://www.bleague.jp/schedule/'
_CLUBS = json.loads((Path(__file__).resolve().parent / 'team_colors.json').read_text('utf-8'))['clubs']
SHORT = {c['name']: c['short'] for c in _CLUBS}
WEEK = '月火水木金土日'


def _load(root, rel, default):
    path = Path(root, rel)
    try:
        return json.loads(path.read_text('utf-8'))
    except (OSError, ValueError):
        return default


def _md(iso):
    d = datetime.fromisoformat(iso[:10])
    return f'{d.month}/{d.day}（{WEEK[d.weekday()]}）'


def _src(url, label):
    return '<a href="' + escape(url) + '" target="_blank" rel="noopener nofollow">' + escape(label) + '</a>'


# ------------------------------------------------------------------ 順位表

def upcoming(calendar, short, today, n=3, done=()):
    """schedule-calendar.json の B.PREMIER の日程から、そのクラブの今日以降の試合を n 件。
    done（終了・中止・延期を公式で確かめた試合の game_id）と、中止・延期の試合は除く。"""
    games = []
    for month in calendar.get('months', []):
        days = ((month.get('leagues') or {}).get('BP') or {}).get('days') or {}
        for day, rows in days.items():
            if day < today:
                continue
            for g in rows:
                if g.get('game_id') in done or g.get('status') in ('cancelled', 'postponed'):
                    continue
                if short in (g.get('home'), g.get('away')) and g.get('date'):
                    games.append(g)
    games.sort(key=lambda g: (g.get('date', ''), g.get('time', '')))
    return games[:n]


def race_html(group, calendar, today, done=()):
    rows = group.get('rows') or []
    if len(rows) < 2:
        return ''
    a, b = rows[0], rows[1]
    rec = lambda r: escape(r.get('w') or '-') + '勝' + escape(r.get('l') or '-') + '敗'
    # ゲーム差は自分で計算せず、公式の順位表の数字をそのまま書く
    lead = ('1位は' + escape(a.get('team') or '未確認') + '（' + rec(a) + '）、2位は' + escape(b.get('team') or '未確認') + '（' + rec(b) + '）。'
            '公式の順位表での2位のゲーム差は「' + escape(b.get('gb') or '未確認') + '」です。')
    out = '<p>' + lead + '</p><div class="race-grid">'
    for row in (a, b):
        short = SHORT.get(row.get('team'))
        out += '<section class="race-card"' + club_attr(row.get('team')) + '><h3>' + escape(row.get('team') or '未確認') + ' の次の試合</h3>'
        games = upcoming(calendar, short, today, done=done) if short else []
        if not games:
            out += '<p class="empty-games">日程を確認中です。</p>'
        for g in games:
            home = g.get('home') == short
            other = g.get('away') if home else g.get('home')
            out += ('<p class="race-game"><a href="' + escape(g.get('source') or SCHEDULE_URL) + '" target="_blank" rel="noopener nofollow">'
                    + _md(g['date']) + ' ' + escape(g.get('time') or '時刻未定') + '　'
                    + ('ホーム' if home else 'アウェー') + ' vs ' + escape(other or '未確認') + '</a></p>')
        out += '</section>'
    return out + '</div>'


def table_html(group):
    heads = ['順位', 'クラブ', '勝', '負', '勝率', '差', '得点', '失点', '得失差']
    keys = ['rank', 'team', 'w', 'l', 'pct', 'gb', 'pf', 'pa', 'diff']
    out = '<div class="tblwrap"><table class="stdtbl"><thead><tr>' + ''.join('<th scope="col">' + h + '</th>' for h in heads) + '</tr></thead><tbody>'
    for row in group.get('rows') or []:
        cells = ''
        for k in keys:
            if k == 'team':
                cells += '<th scope="row"' + club_attr(row.get(k)) + '>' + escape(row.get(k) or '-') + '</th>'
            else:
                cells += '<td>' + escape(row.get(k) or '-') + '</td>'
        out += '<tr>' + cells + '</tr>'
    return out + '</tbody></table></div>'


def standings_body(standings, calendar, today, done=()):
    updated = standings.get('updated') or '未確認'
    body = ('<div class="breadcrumb"><a href="index.html">ホーム</a> ／ <a href="cat-data.html">順位・日程</a> ／ 順位表</div>'
            '<h1>Bリーグ 順位表 2026-27（B.PREMIER）</h1>'
            '<p class="source">最終更新：' + escape(updated) + ' ／ 出典：' + _src(STANDINGS_URL, 'B.LEAGUE公式 順位表') + '</p>'
            '<p>B.PREMIER の東地区・西地区の順位です。公式の順位表を毎日読み込んで作り直しています。'
            '勝ち・負け・勝率・ゲーム差・得点・失点・得失点差は公式の数字のままです。</p>')
    groups = standings.get('groups') or []
    if not groups or not standings.get('started'):
        return body + '<p class="note">順位表を確認中です。' + _src(STANDINGS_URL, '公式の順位表') + 'をご覧ください。</p>'
    jumps = ['<a href="#g' + str(i) + '">' + escape(g.get('name') or '') + 'の順位表</a>' for i, g in enumerate(groups)]
    body += '<nav class="page-jump" aria-label="このページの中">' + ' ／ '.join(jumps + ['<a href="#race">首位争いの次の試合</a>']) + '</nav>'
    for i, group in enumerate(groups):
        body += '<h2 id="g' + str(i) + '">' + escape(group.get('name') or '') + 'の順位表</h2>' + table_html(group)
    body += '<p class="note">「差」は1位とのゲーム差です。同じ勝率のときの並びは公式の順位表のとおりです。</p>'
    body += '<h2 id="race">首位争いの次の試合</h2>'
    for group in groups:
        body += '<h3>' + escape(group.get('name') or '') + '</h3>' + race_html(group, calendar, today, done)
    body += ('<p class="note">日程は ' + _src(SCHEDULE_URL, 'B.LEAGUE公式 日程・結果') + ' から読み込んだものです。'
             '時刻・会場の変更は公式でご確認ください。</p>')
    body += ('<h2>あわせて見る</h2><ul class="page-links">'
             '<li><a href="standings-one-next.html">Bワン・Bネクスト 順位表</a></li>'
             '<li><a href="results.html">Bリーグ 試合結果 速報（最新の試合のスコア）</a></li>'
             '<li><a href="cat-data.html">順位・日程（月ごとの試合日程）</a></li>'
             '<li><a href="stats.html">スタッツリーダー・貢献度ランキング</a></li>'
             '<li><a href="injury.html">インジュアリーリスト・復帰情報</a></li></ul>')
    return body


def standings_page(root, now=None):
    now = now or datetime.now(preview_data.JST)
    standings = _load(root, 'data/standings.json', {})
    calendar = _load(root, 'data/schedule-calendar.json', {})
    today = now.strftime('%Y-%m-%d')
    day = _load(root, 'data/match_articles/article-games-' + today.replace('-', '') + '.json', {})
    done = {g.get('game_id') for g in day.get('games') or []
            if preview_data.is_verified_final(g) or g.get('status') in ('cancelled', 'postponed')}
    body = standings_body(standings, calendar, today, done)
    desc = ('Bリーグ（B.PREMIER）2026-27の順位表。東地区・西地区の勝敗・勝率・ゲーム差・得失点差を'
            '公式の順位表から毎日更新。首位を争うクラブの次の試合日程も載せています。')
    return _finish(stats.page('Bリーグ 順位表 2026-27（東地区・西地区）', desc, 'standings.html', body), 'standings.html')


# ------------------------------------------------------------------ B.ONE・B.NEXT 順位表

# 昇格のしくみの根拠（12/29 に公式で確かめた。年が変わったら見直す）
NEW_LEAGUE_URL = 'https://www.bleague.jp/new-bleague/'
LICENSE_URL = 'https://www.bleague.jp/news_detail/id=660278'
AREA_URL = 'https://www.bleague.jp/news_detail/id=667329'
FORMAT_URL = 'https://www.bleague.jp/regulation/'
LOWER_SOURCE = {'B1': STANDINGS_URL + '?tab=2', 'BN': STANDINGS_URL + '?tab=3'}
LOWER_JP = {'B1': 'Bワン（B.ONE）', 'BN': 'Bネクスト（B.NEXT）'}


def lower_body(lower):
    leagues = lower.get('leagues') or {}
    body = ('<div class="breadcrumb"><a href="index.html">ホーム</a> ／ <a href="cat-data.html">順位・日程</a> ／ Bワン・Bネクスト 順位表</div>'
            '<h1><span class="nb">Bワン・Bネクスト</span> <span class="nb">順位表 2026-27</span></h1>'
            '<p>公式の順位表を毎日更新しています。昨季B2の14クラブのうち12クラブがB.ONEに移りました。</p>'
            '<p>信州と神戸はB.PREMIERにいます。</p>'
            '<nav class="page-jump" aria-label="このページの中"><a href="#one">Bワンの順位表</a> ／ <a href="#next">Bネクストの順位表</a>'
            ' ／ <a href="#up">昇格のしくみ</a></nav>')
    for key, anchor in (('B1', 'one'), ('BN', 'next')):
        data = leagues.get(key) or {}
        source = data.get('source') or LOWER_SOURCE[key]
        body += '<h2 id="' + anchor + '">' + LOWER_JP[key] + 'の順位表</h2>'
        if not data.get('groups') or not data.get('started'):
            body += '<p class="note">順位表を確認中です。' + _src(source, '公式の順位表') + 'をご覧ください。</p>'
            continue
        body += ('<p class="source">最終更新：' + escape(data.get('updated') or '未確認') + ' ／ 出典：'
                 + _src(source, 'B.LEAGUE公式 順位表') + '</p>')
        for group in data['groups']:
            if key == 'B1':
                body += '<h3>' + escape(group.get('name') or '') + '</h3>'
            body += table_html(group)
        if key == 'B1':
            body += '<p>プレーオフに出るのは16クラブです。各地区の1位・2位と、残りのクラブの上位6つが進みます。</p>'
        else:
            body += '<p>地区分けとプレーオフはありません。48試合のリーグ戦の順位が、そのまま年間順位になります。</p>'
    body += '<p class="note">「差」は1位とのゲーム差です。</p>'
    body += ('<h2 id="up">昇格のしくみ</h2>'
             '<p>順位による昇格・降格はありません。所属リーグは、入場者数や売上などの審査で決まります。</p>'
             '<p>2027-28シーズンの審査の基準は、次のとおりです。</p>'
             '<div class="tblwrap"><table class="stdtbl license-tbl"><thead><tr><th scope="col">区分</th><th scope="col">平均入場者数</th><th scope="col">売上高</th></tr></thead><tbody>'
             '<tr><th scope="row">B.ONE</th><td>2,000名<br>（2季連続）</td><td>4億円<br>（2期連続）</td></tr>'
             '<tr><th scope="row">B.ONE 仮入会</th><td>1,500名<br>（2025-26）</td><td>2.5億円<br>（2025年度）</td></tr>'
             '<tr><th scope="row">B.NEXT</th><td>なし</td><td>1億円<br>（2期連続）</td></tr></tbody></table></div>'
             '<p>仮入会は、B.NEXTのライセンスのままB.ONEに入れる制度です。</p>'
             '<p>ウォルガ湘南はこの制度で、2027-28シーズンからB.ONEに入ります。B.ONEは26クラブ、B.NEXTは3クラブになります。</p>'
             '<p>次の審査は2028-29シーズンの分です。2027年10月末までに理事会で審議する予定です。</p>'
             '<p class="source">出典：' + _src(LICENSE_URL, 'クラブライセンス判定結果（2026年10月20日）') + ' ／ '
             + _src(AREA_URL, '2027-28シーズンの地区分け（2026年11月10日）') + ' ／ '
             + _src(NEW_LEAGUE_URL, 'B.革新') + ' ／ ' + _src(FORMAT_URL, 'B.LEAGUEフォーマット') + '</p>')
    body += ('<h2>あわせて見る</h2><ul class="page-links">'
             '<li><a href="standings.html">B.PREMIER 順位表（東地区・西地区）</a></li>'
             '<li><a href="results.html">Bリーグ 試合結果 速報</a></li>'
             '<li><a href="next-games.html">次の試合の登録選手</a></li></ul>')
    return body


def lower_page(root, now=None):
    body = lower_body(_load(root, 'data/standings-lower.json', {}))
    desc = ('Bワン（B.ONE）とBネクスト（B.NEXT）の2026-27順位表。北・東・中・西・南の5地区とB.NEXTの勝敗・勝率・ゲーム差を'
            '公式の順位表から毎日更新。昨季B2のクラブの行き先と、昇格のしくみも載せています。')
    return _finish(stats.page('Bワン・Bネクスト 順位表 2026-27（B2・B3に代わる新リーグ）', desc, 'standings-one-next.html', body), 'standings-one-next.html')


# ------------------------------------------------------------------ 試合結果 速報

def _counts(row):
    games = row.get('games') or []
    done = sum(1 for g in games if preview_data.is_verified_final(g))
    return done, len(games)


def results_body(rows, now, checked=None):
    checked = checked or {}
    body = ('<div class="breadcrumb"><a href="index.html">ホーム</a> ／ <a href="cat-kekka.html">試合結果</a> ／ 試合結果 速報</div>'
            '<h1>Bリーグ 試合結果 速報</h1>'
            '<p class="source">出典：' + _src(SCHEDULE_URL, 'B.LEAGUE公式 日程・結果') + '</p>'
            '<p>B.PREMIER・B.ONE・B.NEXT の最新の試合のスコアです。試合が終わったあと、公式サイトの結果を確かめてから「終了」として載せます。'
            '試合中のスコアは載せていません。</p>')
    if not rows:
        return body + '<p class="note">試合の情報を確認中です。' + _src(SCHEDULE_URL, '公式の日程・結果') + 'をご覧ください。</p>'
    today = now.strftime('%Y-%m-%d')
    played = [r for r in rows if r.get('games') and r.get('date')]
    latest = next((r for r in played if r['date'] <= today), None)
    previous = next((r for r in played if latest and r['date'] < latest['date']), None)
    sections = [('今日の試合' if latest and latest['date'] == today else '直近の試合結果', latest),
                ('その前の試合日の結果', previous)]
    jumps = ['<a href="#d' + str(i) + '">' + label + '</a>' for i, (label, r) in enumerate(sections) if r]
    body += '<nav class="page-jump" aria-label="このページの中">' + ' ／ '.join(jumps + ['<a href="#how">速報の見方</a>']) + '</nav>'
    for i, (label, row) in enumerate(sections):
        if not row:
            continue
        done, total = _counts(row)
        body += ('<h2 id="d' + str(i) + '">' + label + '　' + _md(row['date']) + '</h2>'
                 '<p class="result-count">' + str(total) + '試合のうち ' + str(done) + '試合が終了'
                 + ('（公式の確認：' + escape(checked[row['date']]) + '）' if checked.get(row['date']) else '') + '</p>'
                 '<div class="date-panel">' + browse_ui.day_body(row, now=now) + '</div>'
                 '<p><a class="day-detail" href="article-games-' + row['date'].replace('-', '') + '.html">'
                 + _md(row['date']) + 'の結果と選手ランキング ›</a></p>')
    if not latest:
        body += '<p class="note">表示できる試合日がまだありません。</p>'
    body += ('<h2 id="how">速報の見方</h2><ul class="page-links">'
             '<li><b>終了</b>：公式サイトで最終スコアを確かめた試合です。勝ったクラブに「勝利」の札が付きます。</li>'
             '<li><b>試合前・試合中・結果確認中</b>：まだ最終スコアを確かめていない試合です。スコアは「—」のままです。</li>'
             '<li><b>中止・延期</b>：公式の発表どおりに書いています。</li>'
             '<li>スコアを押すと、その日の試合記事（結果と選手ランキング）が開きます。</li></ul>'
             '<p class="note">数字の誤りに気づいたときは、公式の発表を正としてください。</p>')
    body += ('<h2>あわせて見る</h2><ul class="page-links">'
             '<li><a href="cat-kekka.html">試合結果（日付から選ぶ・過去の記事）</a></li>'
             '<li><a href="standings.html">Bリーグ 順位表（東地区・西地区）</a></li>'
             '<li><a href="next-games.html">次の試合の登録選手</a></li>'
             '<li><a href="stats.html">スタッツリーダー・貢献度ランキング</a></li></ul>')
    return body


def results_page(root, now=None):
    now = now or datetime.now(preview_data.JST)
    state = _load(root, 'data/match_articles/result-status.json', {}).get('dates') or {}
    checked = {d: v.get('content_as_of') for d, v in state.items() if v.get('state') == 'ok' and v.get('content_as_of')}
    body = results_body(browse_ui.summaries(root, now), now, checked)
    desc = ('Bリーグの試合結果を速報。B.PREMIER・B.ONE・B.NEXT の今日と直近の試合のスコアを、'
            '試合後に公式の結果を確かめて載せます。勝ったクラブと、その日の試合記事へのリンクもまとめています。')
    return _finish(stats.page('Bリーグ 試合結果 速報（今日のスコア一覧）', desc, 'results.html', body), 'results.html')


PAGE_STYLE = ('<style>.fixed-page .page-jump{margin:.6em 0 1.2em;line-height:1.9}'
              '.fixed-page .page-jump a,.fixed-page .page-links a{text-decoration:underline;text-underline-offset:3px;font-weight:600}'
              '.fixed-page .page-jump a{white-space:nowrap}'
              '.fixed-page h1,.fixed-page h2,.fixed-page h3{text-wrap:balance}'
              '.fixed-page .stdtbl th[scope=row]{min-width:9.5em;text-align:left;white-space:normal}'
              '.fixed-page .match-row small::after{content:"記事を見る \\203A";margin-left:.7em;text-decoration:underline;text-underline-offset:3px}'
              '.fixed-page .race-game{margin:.3em 0}.fixed-page .nb{display:inline-block}.fixed-page .license-tbl{min-width:0}.fixed-page .license-tbl th[scope=row]{min-width:0}.fixed-page .license-tbl tbody td{text-align:center;font-weight:400}</style>')


def _finish(html, name):
    html = html.replace('</head>', PAGE_STYLE + '\n</head>', 1)
    canon = '<link rel="canonical" href="' + stats.SITE_URL + name + '">'
    if 'rel="canonical"' not in html:
        html = html.replace('</title>', '</title>\n' + canon, 1)
    # 固定ページなので og:type は website。読み物の幅・表の見た目は試合記事と同じ class を使う
    html = html.replace('<meta property="og:type" content="article">', '<meta property="og:type" content="website">', 1)
    return html.replace('<article class="article stats-article">', '<article class="article stats-article match-article fixed-page">', 1)


def write(root, now=None):
    """3ページを書く。中身が変わったときだけ書き、変わったかどうかを返す。"""
    changed = False
    for name, make in (('standings.html', standings_page), ('standings-one-next.html', lower_page), ('results.html', results_page)):
        try:
            html = make(root, now)
        except Exception as exc:  # データが欠けていても、ほかのページの自動更新は止めない（前の版を残す）
            print('[fixed_pages] ' + name + ' を作れませんでした（前の版のまま）：' + type(exc).__name__ + ' ' + str(exc))
            continue
        path = Path(root, name)
        if not path.exists() or path.read_text('utf-8') != html:
            path.write_text(html, encoding='utf-8')
            changed = True
    return changed
