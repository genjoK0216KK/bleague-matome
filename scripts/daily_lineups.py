"""League-scoped daily candidate selections from verified per-game roster snapshots."""
import json
from datetime import datetime, timedelta
from pathlib import Path
try:
    from . import preview_data as data, official_data as official
except ImportError:
    import preview_data as data
    import official_data as official


def select(players, season, league):
    ranked = data.position_rankings(players, season=season, competition=league, metric='EFF')
    used, teams = set(), []
    for _ in range(2):
        team = []
        for position in data.POSITIONS:
            candidate = next((p for p in ranked['positions'][position] if p['player_id'] not in used), None)
            if candidate:
                used.add(candidate['player_id'])
            team.append((position, candidate))
        teams.append(team)
    return teams


def ahead(game, now):
    return bool(game.get('starts_at')) and datetime.fromisoformat(game['starts_at']) > now


def bundle_path(root, game):
    return Path(root)/'data/match_articles'/('players-'+game['game_id']+'.json')


def saved_bundle(root, game, date):
    """同じ試合・同じ日・両チームがそろった保存分だけを返す。"""
    path = bundle_path(root,game)
    if not path.exists():
        return None
    bundle = json.loads(path.read_text())
    saved = bundle['game']
    identity = all(saved.get(k) == game.get(k) for k in ('game_id','competition','season','home_id','away_id'))
    roster_complete = {p.get('team_id') for p in bundle['players']} == {game.get('home_id'),game.get('away_id')} and all(p.get('competition')==game['competition'] and p.get('season')==game['season'] and p.get('aggregation')=='average' for p in bundle['players'])
    return bundle if identity and roster_complete and data.jst_date(saved['starts_at']) == date else None


def reusable(bundle, game, now):
    """36時間以内の名簿は使い回す。開始後は過ぎても取り直さない（試合前の平均が試合後の値に変わらないように）。"""
    if not bundle:
        return False
    started = bool(game.get('starts_at')) and not ahead(game,now)
    return started or timedelta(0) <= now-datetime.fromisoformat(bundle['retrieved_at']) <= timedelta(hours=36)


def new_bundle(client, game, date):
    """名簿を公式から取る（平均はまだ入れない）。開始後の試合の補いにも使う。"""
    if client is None or not hasattr(client,'get'):
        raise ValueError('全対戦チームの選手データが未取得')
    year = int(game['season'][:4])
    verified = official.parse_game(client.get(game['source']),game['game_id'],year)
    if (data.jst_date(verified['starts_at']) != date or
            any(verified.get(k) != game.get(k) for k in ('competition','season','home_id','away_id'))):
        raise ValueError('公式試合の日時・リーグ・対戦チームが不一致')
    players = []
    for side in ('home','away'):
        players.extend(official.fetch_roster(client,game[side+'_id'],game[side],year,game['competition']))
    urls = {p['position_source'] for p in players if p.get('position_source')}
    times = [s['retrieved_at'] for s in client.sources if s['url'] in urls]
    if not times:
        raise ValueError('選手資料の取得時刻が未確認')
    return {'game':verified,'players':players,'retrieved_at':min(times)}


def put_averages(bundle, averages):
    changed = False
    for p in bundle['players']:
        stat = averages.get(p['player_id'],{})
        new = dict(metric='EFF',aggregation='average',average=stat.get('average'),games=stat.get('games'),
                   stats_source=stat.get('stats_source'),coverage_complete=stat.get('average') is not None)
        if any(str(p.get(k)) != str(v) for k,v in new.items()):
            p.update(new);changed = True
    return changed


def current_averages(client, games, saved, now):
    """公式の今の今季平均をリーグで1回取る。返り値は (平均, 取得時刻, 使えない理由)。
    開始前の試合の保存分とくらべて、一覧から消えた選手がいるか、試合数の減った選手が多ければ、抜け・古い一覧とみて使わない。
    移籍した選手は公式が新しいチームだけで数え直すので、少しの減りは正しい（12/27 群馬のベル 22試合→1試合）。"""
    if client is None or not hasattr(client,'get') or not any(ahead(g,now) or not reusable(b,g,now) for g,b in zip(games,saved)):
        return None, None, None
    try:
        averages = official.fetch_averages(client,int(games[0]['season'][:4]),games[0]['competition'])
    except (ValueError, official.requests.RequestException) as exc:
        return None, None, '今季平均を取得できない: '+str(exc)[:200]
    urls = {row.get('stats_source') for row in averages.values()}
    times = [s['retrieved_at'] for s in client.sources if s['url'] in urls]
    if not averages or not times:
        return None, None, '今季平均の取得時刻が未確認'
    known = {p['player_id']:p for g,b in zip(games,saved) if b and ahead(g,now) for p in b['players'] if p.get('average') is not None}
    fewer = [pid for pid,p in known.items() if averages.get(pid,{}).get('average') is not None and int(averages[pid].get('games') or 0) < int(p.get('games') or 0)]
    if set(known)-set(averages) or len(fewer) > max(3, len(known)//20):
        return None, None, '公式の今季平均の一覧に抜けがある'
    return averages, min(times), None


def league_bundles(client, root, games, date, now):
    """リーグの全試合の名簿と平均。全部そろってから最後にまとめて保存する（途中で失敗したら何も書かない）。
    平均が使えないときは、リーグ全部を保存済みの平均のままにする。"""
    saved = [saved_bundle(root,g,date) for g in games]
    averages, averages_at, error = current_averages(client,games,saved,now)
    bundles, dirty = [], []
    for game, old in zip(games,saved):
        if reusable(old,game,now):
            bundle = old
            changed = bool(averages) and ahead(game,now) and put_averages(bundle,averages)
        else:
            if not averages and not old and error:
                raise ValueError(error)
            bundle = new_bundle(client,game,date)
            put_averages(bundle, averages or {p['player_id']:p for p in old['players']})
            changed = True
        if error and not any(p.get('average') is not None for p in bundle['players']):
            raise ValueError(error)      # 使える平均が1人もない試合は、空の表を出さない
        bundles.append(bundle)
        if changed:
            dirty.append((bundle_path(root,game),bundle))
    for path, bundle in dirty:
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(bundle,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    return bundles, averages_at, error


def collect(client, root, summary):
    now = datetime.now(data.JST)
    result = {}
    for league in official.LEAGUES:
        games = [g for g in summary['games'] if g['competition'] == league and g['status'] not in ('cancelled','postponed')]
        if not games:
            continue
        try:
            if not summary['schedule_complete'].get(league):
                raise ValueError('日程取得が未完了')
            bundles, averages_at, averages_error = league_bundles(client,root,games,summary['date'],now)
            records = official.injury_records(client.get(official.BASE+'/news/injury.html'))
            players, times = {}, []
            for bundle in bundles:
                roster = bundle['players']
                for p in roster:
                    # Re-evaluate current IL; old registration/removal never overrides current evidence.
                    for key in ('availability_source','availability_detail','il_removed_date','il_source'):
                        p.pop(key,None)
                    p['availability']='unknown'
                official.apply_injuries(client, roster, [r for r in records if r['active']], bundle['game'], [r for r in records if not r['active']][:5])
                try:
                    from .match_articles import verified_recent_returns
                except ImportError:
                    from match_articles import verified_recent_returns
                confirmation_path = Path(__file__).resolve().parent.parent/'data/il-return-confirmations.json'
                confirmations = json.loads(confirmation_path.read_text()) if confirmation_path.exists() else {}
                verified_recent_returns(roster, confirmations, now)
                for p in roster:
                    if p['player_id'] in players and players[p['player_id']] != p:
                        raise ValueError('同一選手の記録が不一致')
                    players[p['player_id']] = p
                times.append(bundle['retrieved_at'])
            pool = data.position_rankings(list(players.values()), season=games[0]['season'], competition=league, metric='EFF')
            pool = list({p['player_id']: dict(player_id=p['player_id'], name=p['name'], team=p['team'], average=p['average'])
                         for ps in pool['positions'].values() for p in ps}.values())
            result[league] = {'teams': select(list(players.values()),games[0]['season'],league), 'pool': pool, 'retrieved_at':min(times), 'averages_at':averages_at, 'averages_error':averages_error, 'sources':sorted({p[k] for p in players.values() for k in ('position_source','stats_source','il_source') if p.get(k)} | {official.BASE+'/news/injury.html'})}
        except (ValueError, official.requests.RequestException) as exc:
            result[league] = {'error': str(exc)}
    return result
