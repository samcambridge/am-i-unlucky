"""Was I unlucky? Opening hands vs pure math (hypergeometric).

    python scripts/luck.py REPLAY_DIR

Lands in your first 7 cards, grouped by the number of known lands in your
deck, compared with expected counts. Post-keep draw luck requires validated
draw events, which these replays have not yet been checked for.
Use --library-delta to inspect descriptive library/visible-land changes only.
"""
import argparse
import os
import sys
from collections import Counter
from math import comb

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from endstep.replay import Replay, is_land  # noqa: E402
try:
    from .games import analyse, replay_files  # noqa: E402
except ImportError:  # run directly as a script
    from games import analyse, replay_files  # noqa: E402


def hyp(k, lands, n=7, deck=60):
    return comb(lands, k) * comb(deck - lands, n - k) / comb(deck, n)


def first_sevens(path):
    """Opening hands, observed land names, and names with known card types."""
    r = Replay(path)
    land_names, typed_names, out, game, done = set(), set(), [], 0, set()

    def classify(card):
        if not card or not card.get('name') or not card.get('types'):
            return
        typed_names.add(card['name'])
        if is_land(card):
            land_names.add(card['name'])
    for rec, st in r.walk():
        if st:
            for p in st.get('players') or []:
                for z in ('hand', 'battlefield', 'graveyard', 'exile'):
                    for c in (p or {}).get(z) or []:
                        classify(c)
            pending = st.get('pendingAction') or {}
            if pending.get('contextType') == 'sideboard':
                for card in pending.get('cardOptions') or []:
                    classify(card)
        if rec.get('k') != 'event':
            continue
        e = rec['event']; t = e['type']
        if t == 'GAME_STARTED':
            game += 1
        elif t in ('MULLIGAN', 'HAND_KEPT') and e.get('playerName') == r.me and game not in done \
                and (t == 'HAND_KEPT' or 'chose' in e.get('message', '')):
            done.add(game)
            hand = [c for c in (r.player(st) or {}).get('hand', []) if c]
            if len(hand) == 7 and all(c.get('types') for c in hand):
                out.append((game, sum(map(is_land, hand))))
    return out, land_names, typed_names


def library_delta(g, opening_lands):
    """Descriptive changes, not draws or a measure of luck.

    A fetch, tutor, mill, scry, cards returned to a library or tokens can
    change the underlying snapshots without representing a random draw.
    """
    turns = [turn['main1'] for turn in g['turns'] if 'main1' in turn]
    if g.get('mulls') or len(turns) < 5 or len(g.get('deck') or []) != 60:
        return None
    fifth = turns[4]
    return 53 - fifth['lib'], fifth['lands_seen'] - opening_lands


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('replay_dir')
    ap.add_argument('--library-delta', action='store_true',
                    help='display descriptive net changes, not draws or a luck estimate')
    a = ap.parse_args()
    hands, deltas, unknown_deck = [], [], 0
    for f in replay_files(a.replay_dir):
        try:
            sevens, land_names, typed_names = first_sevens(f)
            games = {g['n']: g for g in analyse(f)}
        except Exception as ex:
            print('skipped', os.path.basename(f), '-', ex, file=sys.stderr)
            continue
        for n, h_lands in sevens:
            g = games.get(n)
            if not g or len(g.get('deck') or []) != 60:
                continue
            if not set(g['deck']).issubset(typed_names):
                unknown_deck += 1
                continue
            deck_lands = sum(1 for c in g['deck'] if c in land_names)
            if h_lands > deck_lands:
                unknown_deck += 1
                continue
            hands.append((h_lands, deck_lands))
            delta = library_delta(g, h_lands)
            if delta is not None:
                deltas.append(delta)

    print(f'Opening 7s: {len(hands)} (skipped for unknown deck card types: {unknown_deck})')
    for dl in sorted(set(h[1] for h in hands)):
        H = [h for h in hands if h[1] == dl]
        obs = Counter(min(h[0], 5) for h in H)
        print(f'\n{dl}-land deck: {len(H)} hands')
        for k in range(6):
            exp = len(H) * (hyp(k, dl) if k < 5 else sum(hyp(j, dl) for j in range(5, 8)))
            print(f'  {k if k < 5 else "5+"} lands: {obs.get(k, 0):4d}   expected {exp:6.1f}')
    print(f'\nPost-keep draw luck not estimated: {len(deltas)} eligible windows lack validated draw events.')
    if a.library_delta and deltas:
        total_library, total_visible_lands = map(sum, zip(*deltas))
        print(f'Descriptive net changes only ({len(deltas)} games, through own turn 5): '
              f'library depletion {total_library}, visible-land change {total_visible_lands}.')
        print('These include non-draw effects and must not be interpreted as draw counts.')


if __name__ == '__main__':
    main()
