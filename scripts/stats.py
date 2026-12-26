"""Quick stats from games.json (made by games.py), with optional charts.

    python scripts/stats.py games.json [--charts OUT_DIR] [--deck-has "Card A" "Card B"]

- mulligans: how often you keep 7 / 6 / 5 and the win rate for each
- lands in a kept 7-card hand vs win rate (games without a mulligan)
- game length (your turns) vs win rate
- play vs draw
--deck-has keeps only games where your deck contains all the given cards
(useful when your replays mix several decks). Charts need matplotlib.
"""
import argparse
import json
import math
from collections import defaultdict


def wilson_interval(wins, total, z=1.959963984540054):
    """Wilson score interval for a binomial proportion, valid at 0 and 100%."""
    if not 0 <= wins <= total or total <= 0:
        raise ValueError('expected 0 <= wins <= total and total > 0')
    p = wins / total
    denom = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    half_width = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return max(0.0, center - half_width), min(1.0, center + half_width)


def wr(rows):
    n = len(rows); w = sum(rows)
    if not n:
        return '   -'
    low, high = wilson_interval(w, n)
    return f'{w:4d}-{n - w:<4d} {100 * w / n:5.1f}% (95% CI {100 * low:.1f}–{100 * high:.1f}%)'


def table(title, groups, order=None):
    print(f'\n{title}')
    for k in order or sorted(groups):
        if groups.get(k):
            print(f'  {str(k):>6}: {len(groups[k]):4d} games  {wr(groups[k])}')


def bar_chart(path, title, labels, rows):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    vals = [100 * sum(r) / len(r) if r else 0 for r in rows]
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=100)
    ax.bar([str(x) for x in labels], vals, color='#5aa9e6', width=.6)
    for i, r in enumerate(rows):
        if r:
            ax.text(i, vals[i] + 2, f'{vals[i]:.0f}%\n{sum(r)}-{len(r) - sum(r)}', ha='center')
    ax.axhline(50, color='grey', lw=1, ls='--'); ax.set_ylim(0, 110); ax.set_ylabel('games won, %')
    ax.set_title(title); fig.tight_layout(); fig.savefig(path); plt.close(fig)
    print('chart ->', path)



def build_table(rows):
    """Descriptive build comparisons, preserving recorded vs decided sample size."""
    groups = defaultdict(list)
    for g in rows:
        groups[(g.get('build') is None, g.get('build') or '')].append(g)
    print('\nBuild comparison (labels supplied by tester, not verified deck identity)')
    def summary(label, games):
        decided = [g['win'] for g in games if g.get('win') is not None]
        matches = len({g['match'] for g in games if g.get('match') is not None})
        print(f'  {label}: {len(games)} recorded / {len(decided)} decided games, '
              f'{matches} replay(s); {wr(decided)}')
    for (unknown, build), games in sorted(groups.items()):
        summary('Unlabelled' if unknown else build, games)
        if unknown:
            continue
        matchups = defaultdict(list)
        for g in games:
            matchups[g.get('matchup') or 'Unlabelled matchup'].append(g)
        for matchup, group in sorted(matchups.items()):
            summary(f'  {matchup}', group)
            for label, predicate in (
                    ('Game 1', lambda g: g.get('n') == 1),
                    ('Game 2+', lambda g: isinstance(g.get('n'), int) and g['n'] > 1),
                    ('Play', lambda g: g.get('on_play') is True),
                    ('Draw', lambda g: g.get('on_play') is False)):
                bucket = [g for g in group if predicate(g)]
                if bucket:
                    summary(f'    {label}', bucket)
    print('Game-level intervals assume independent observations; games within a match are related.')
    print('Do not rank builds from pooled win rates unless matchup and play/draw mixes are comparable.')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('games_json')
    ap.add_argument('--charts')
    ap.add_argument('--deck-has', nargs='*', default=[])
    ap.add_argument('--by-build', action='store_true', help='compare supplied build labels and matchups')
    a = ap.parse_args()
    with open(a.games_json) as handle:
        rows = json.load(handle)
    if a.by_build:
        if a.deck_has:
            ap.error('--by-build cannot be combined with --deck-has; filtering a post-board deck would bias build comparisons')
        build_table(rows)
    G = [g for g in rows if g.get('win') is not None]
    G = [g for g in G if all(c in (g.get('deck') or []) for c in a.deck_has)]
    print(f'{len(G)} decided games (draws, unfinished and unknown outcomes excluded)')

    kept = defaultdict(list)
    for g in G:
        if g.get('kept'):
            kept[g['kept']].append(g['win'])
    table('Cards kept (after mulligans)', kept, sorted(kept, reverse=True))

    lands = defaultdict(list)
    for g in G:
        if g.get('kept') == 7 and not g['mulls'] and g.get('kept_lands') is not None:
            lands[g['kept_lands']].append(g['win'])
    table('Lands in a kept 7 (no mulligan)', lands)

    order = ['<=5', '6-8', '9-12', '13+']
    length = defaultdict(list)
    for g in G:
        t = len(g['turns'])
        length[order[0] if t <= 5 else order[1] if t <= 8 else order[2] if t <= 12 else order[3]].append(g['win'])
    table('Game length (your turns)', length, order)

    table('Play / draw', {'play': [g['win'] for g in G if g.get('on_play') is True], 'draw': [g['win'] for g in G if g.get('on_play') is False]},
          ['play', 'draw'])
    print('\n95% Wilson intervals quantify sampling uncertainty; overlapping intervals are not a formal comparison test.')

    if a.charts:
        import os
        os.makedirs(a.charts, exist_ok=True)
        ks = sorted(lands)
        bar_chart(os.path.join(a.charts, 'lands_in_hand.png'), 'Lands in kept 7 vs win rate', ks, [lands[k] for k in ks])
        bar_chart(os.path.join(a.charts, 'game_length.png'), 'Game length (your turns) vs win rate', order, [length[k] for k in order])


if __name__ == '__main__':
    main()
