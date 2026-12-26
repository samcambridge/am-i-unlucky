"""Extract one record per game from a folder of Endstep replays.

For every game: your exact deck (from the sideboard screen), play/draw, mulligans,
cards kept, result, and a snapshot of each of your turns (lands on the battlefield,
lands and spells in hand, land drop made, untapped lands at end of turn).

    python scripts/games.py REPLAY_DIR [-o games.json]

Your name is read from each replay's header, so it works for anyone's replays.
"""
import argparse
import csv
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from endstep.replay import Replay, is_land, game_result, SideboardDecks  # noqa: E402


def snapshot(r, st):
    P = r.player(st)
    hand = [c for c in P['hand'] if c]
    bf = [c for c in P['battlefield'] if c]
    own = lambda zone: [c for c in P.get(zone) or [] if c and not c.get('isToken')]
    seen = own('hand') + own('battlefield') + own('graveyard') + own('exile')
    return dict(
        lands_bf=sum(is_land(c) for c in bf),
        untapped_lands=sum(is_land(c) and not c.get('tapped') for c in bf),
        creatures_bf=sum('Creature' in (c.get('types') or []) for c in bf),
        hand_lands=sum(is_land(c) for c in hand),
        hand_spells=[(c['name'], c.get('cmc')) for c in hand if not is_land(c)],
        lib=P['librarySize'],
        lands_seen=sum(is_land(c) for c in seen),
    )


def analyse(path):
    r = Replay(path)
    ME = r.me
    games, g, owner = [], None, None
    decks = SideboardDecks(ME)
    st = None
    for rec, st in r.walk():
        k = rec.get('k')
        decks.observe(rec, st)
        if k != 'event':
            continue
        e = rec['event']; t = e['type']
        if t == 'GAME_STARTED':
            message = e.get('message') or ''
            on_play = (True if message.startswith(f'Game started. {ME} goes')
                       else False if message.startswith(f'Game started. {r.opponent} goes')
                       else None)
            g = dict(n=len(games) + 1, on_play=on_play, mulls=0, kept=None,
                     win=None, result='unfinished', end_turn=None, turns=[], deck_idx=decks.start_game())
            games.append(g); owner = None
        elif g is None:
            continue
        elif t == 'MULLIGAN' and e.get('playerName') == ME and 'chose' in e['message']:
            g['mulls'] += 1
        elif t == 'HAND_KEPT' and e.get('playerName') == ME:
            g['kept'] = e.get('amount')
            hand = [c for c in r.player(st)['hand'] if c]
            g['kept_lands'] = sum(map(is_land, hand))
            g['kept_hand'] = [c.get('name') for c in hand]
        elif t == 'TURN_BEGAN':
            if owner == ME and g['turns']:
                end = snapshot(r, st)
                g['turns'][-1].update(end_untapped=end['untapped_lands'], end_hand_lands=end['hand_lands'],
                                      end_lands_bf=end['lands_bf'], end_hand_spells=end['hand_spells'])
            owner = e.get('playerName')
            if owner == ME:
                g['turns'].append(dict(turn=e['turnNumber'], land_played=False))
        elif t == 'TURN_PHASE' and e.get('phase') == 'MAIN1' and owner == ME and g['turns'] and 'main1' not in g['turns'][-1]:
            g['turns'][-1]['main1'] = snapshot(r, st)
        elif t == 'LAND_PLAYED' and e.get('playerName') == ME and owner == ME and g['turns']:
            g['turns'][-1]['land_played'] = True
        elif t == 'GAME_OUTCOME':
            g['result'], g['win'] = game_result(e, ME, r.opponent)
            g['end_turn'] = e.get('turnNumber')
            g['end_reason'] = e.get('endReason')
    for g in games:
        idx = g.pop('deck_idx')
        if idx is not None:
            g['deck'] = list(idx)
            g['deck_source'] = 'sideboard_submit'
        elif g['n'] == 1 and decks.first_pool is not None and len(decks.first_pool) == 75:
            g['deck'] = decks.first_pool[:60]
            g['deck_source'] = 'inferred_first_60_of_75'
        else:
            g['deck_source'] = 'unknown'
    return games


def replay_files(folder):
    pats = ('*.esreplay', '*.jsonl.gz', '*.jsonl')
    return sorted(f for p in pats for f in glob.glob(os.path.join(folder, p)))



def load_manifest(path):
    """Explicit match-level build labels; do not infer from submitted deck cards."""
    with open(path, newline='', encoding='utf-8-sig') as handle:
        reader = csv.DictReader(handle)
        if not {'replay', 'build'} <= set(reader.fieldnames or []):
            raise ValueError('manifest requires replay and build columns')
        labels = {}
        for row in reader:
            replay = (row.get('replay') or '').strip()
            build = (row.get('build') or '').strip()
            if not replay or not build:
                raise ValueError('manifest contains a missing replay or build')
            if replay != os.path.basename(replay) or replay in labels:
                raise ValueError(f'manifest contains a path or duplicate replay: {replay}')
            labels[replay] = {'build': build, 'build_source': 'manifest',
                              'matchup': (row.get('matchup') or '').strip() or None}
        return labels


def prefix_label(path):
    """Read an opt-in build label from a filename such as B_012.esreplay."""
    match = re.fullmatch(r'([A-Za-z0-9-]+)_([0-9]+)\.(esreplay|jsonl(?:\.gz)?)',
                         os.path.basename(path))
    return {'build': match[1], 'build_source': 'filename'} if match else {}



def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('replay_dir')
    ap.add_argument('-o', '--out', default='games.json')
    ap.add_argument('--numbered', action='store_true',
                    help='store match_001, ... instead of the file name (file names may contain nicks)')
    labels = ap.add_mutually_exclusive_group()
    labels.add_argument('--build-prefix', action='store_true',
                        help='read explicit build labels from names such as B_012.esreplay')
    labels.add_argument('--manifest', help='CSV with replay,build and optional matchup columns')
    a = ap.parse_args()
    try:
        manifest = load_manifest(a.manifest) if a.manifest else {}
    except (OSError, ValueError) as ex:
        ap.error(str(ex))
    rows = []
    files = replay_files(a.replay_dir)
    if a.manifest:
        missing = set(manifest) - {os.path.basename(f) for f in files}
        if missing:
            ap.error('manifest references missing replay(s): ' + ', '.join(sorted(missing)))
    if a.build_prefix:
        named = [prefix_label(f) for f in files]
        keys = [re.sub(r'\.(esreplay|jsonl(?:\.gz)?)$', '', os.path.basename(f))
                for f, label in zip(files, named) if label]
        if len(keys) != len(set(keys)):
            ap.error('duplicate build-prefixed replay keys; keep only one copy of each match')
    for i, f in enumerate(files, 1):
        metadata = (manifest.get(os.path.basename(f), {}) if a.manifest
                    else prefix_label(f) if a.build_prefix else {})
        try:
            gs = analyse(f)
        except Exception as ex:  # a broken/partial file should not stop the batch
            print('skipped', os.path.basename(f), '-', ex, file=sys.stderr)
            continue
        for g in gs:
            g['match'] = f'match_{i:03d}' if a.numbered else os.path.basename(f)
            if a.manifest or a.build_prefix:
                g.update(metadata or {'build': None, 'build_source': 'unknown'})
            rows.append(g)
    with open(a.out, 'w') as fh:
        json.dump(rows, fh, indent=1)
    print(len(rows), 'games ->', a.out)


if __name__ == '__main__':
    main()
