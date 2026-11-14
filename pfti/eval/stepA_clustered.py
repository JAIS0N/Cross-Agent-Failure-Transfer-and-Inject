"""Step A (Prof. Hailu, Nov 13): task-clustered comparisons on the Step 4 run (passes averaged).
Unit = task. For each task: mean success (over models x passes) per setting.
Difference reported in runs (task-mean difference x runs per task, summed).
CI: percentile bootstrap over tasks (10,000 resamples); p: exact sign-flip
randomization test over tasks (all 2^k flips)."""
import itertools, json, sys
import numpy as np, pandas as pd
rng = np.random.default_rng(20261113)
STEP2 = ('strict', 'budget', 'side_effect', 'vague')
STEP4 = ('own_mistake', 'time_passes', 'reworded', 'lookalike')

def load(path):
    df = pd.DataFrame([json.loads(l) for l in open(path)])
    df = df[df.get('error').isna()] if 'error' in df else df
    df['group'] = np.where(df.family.isin(STEP2), 'step2',
                           np.where(df.family.isin(STEP4), 'step4', 'earlier'))
    return df

def compare(df, a, b, col='success'):
    t = df[df['mode'].isin([a, b])].groupby(['scenario', 'mode'])[col].agg(['sum', 'mean', 'count']).unstack()
    s = t['sum']; n = int(t['count'][a].iloc[0])
    d = (t['mean'][b] - t['mean'][a]).values            # per-task difference in rate
    k = len(d)
    boots = rng.choice(d, size=(10000, k), replace=True).mean(1) * n * k
    lo, hi = np.percentile(boots, [2.5, 97.5])
    if k <= 16:
        flips = np.array(list(itertools.product([1, -1], repeat=k)))
        null = np.abs((flips * d).sum(1)); p = float((null >= abs(d.sum()) - 1e-12).mean())
    else:
        null = np.abs((rng.choice([1, -1], size=(20000, k)) * d).sum(1)); p = float((null >= abs(d.sum()) - 1e-12).mean())
    return dict(a=int(s[a].sum()), b=int(s[b].sum()), diff=float(d.sum() * n), lo=float(lo), hi=float(hi), p=p,
                tasks=k, better=int((d > 0).sum()), worse=int((d < 0).sum()), runs_per_task=n)
