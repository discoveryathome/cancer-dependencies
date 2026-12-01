"""Independent replay of saved compact-candidate metrics (session's own code; imports nothing from the repo).

Recomputes each candidate's `metrics` block from the committed development extract,
candidate fold models and baseline reference models, two ways:
  native  - float64 NumPy, same formula order as the project's verifier
  exact   - exact rational arithmetic (fractions.Fraction) on the decoded float64 inputs,
            rounded once at the end
and reports, per candidate, how many float leaves differ from the saved JSON and by how much.
Usage: python -I replay_independent.py REPO_ROOT OUT_JSON
"""
import json, math, sys
from fractions import Fraction
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(sys.argv[1]); OUT = ROOT / 'research/readiness-20261021'
PREFIX = ('expr:', 'cn:', 'damaging:', 'hotspot:')


def predict(model, frame):
    kind = model['kind']
    if kind == 'constant':
        return np.full(len(frame), model['value'])
    if kind == 'lineage':
        return np.array([model['means'].get(str(x), model['fallback']) for x in frame.lineage])
    feats = model['features']
    assert all(f.startswith(PREFIX) for f in feats)
    x = frame[feats].to_numpy(float)
    x = np.where(np.isnan(x), np.asarray(model['medians']), x)
    if kind == 'rule':
        return np.where(x[:, 0] <= model['threshold'], model['left'], model['right'])
    if kind == 'linear':
        return model['intercept'] + ((x - model['center']) / model['scale']) @ np.asarray(model['coef'])
    raise ValueError(kind)


def native(y, p, refs, lineages, counts):
    y = np.asarray(y); p = np.asarray(p); lin = np.asarray(lineages)
    mse = float(np.mean((y - p) ** 2))
    out = dict(n=len(y), mse=mse, max_features=max(counts), skill_vs={}, lineages=[])
    for k, v in refs.items():
        ref = float(np.mean((y - np.asarray(v)) ** 2)); out['skill_vs'][k] = 1 - mse / ref
    strong = np.asarray(refs['strong_linear'])
    for lab in sorted(set(lineages)):
        m = lin == lab
        out['lineages'].append(dict(lineage=lab, n=int(m.sum()), mse=float(np.mean((y[m] - p[m]) ** 2)),
                                    strong_linear_mse=float(np.mean((y[m] - strong[m]) ** 2))))
    return out


def exact(y, p, refs, lineages, counts):
    F = Fraction
    def mse(a, b, idx=None):
        idx = range(len(a)) if idx is None else idx
        s = sum((F(float(a[i])) - F(float(b[i]))) ** 2 for i in idx); return s / len(idx)
    m = mse(y, p)
    out = dict(n=len(y), mse=float(m), max_features=max(counts), skill_vs={}, lineages=[])
    for k, v in refs.items():
        out['skill_vs'][k] = float(1 - m / mse(y, v))
    for lab in sorted(set(lineages)):
        idx = [i for i, l in enumerate(lineages) if l == lab]
        out['lineages'].append(dict(lineage=lab, n=len(idx), mse=float(mse(y, p, idx)),
                                    strong_linear_mse=float(mse(y, refs['strong_linear'], idx))))
    return out


def leaves(obj, path=''):
    if isinstance(obj, dict):
        for k in sorted(obj):
            yield from leaves(obj[k], f'{path}/{k}')
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from leaves(v, f'{path}/{i}')
    else:
        yield path, obj


def compare(saved, new):
    s = dict(leaves(saved)); n = dict(leaves(new))
    s = {k: v for k, v in s.items() if not k.endswith('/support')}
    if set(s) != set(n):
        return dict(structural=sorted(set(s) ^ set(n)))
    diffs = []
    for k in s:
        a, b = s[k], n[k]
        if isinstance(a, float) or isinstance(b, float):
            if a != b: diffs.append((k, abs(a - b), abs(a - b) / max(abs(a), abs(b))))
        elif a != b or type(a) != type(b):
            return dict(structural=[k])
    return dict(float_leaves=sum(isinstance(v, float) for v in s.values()), differing=len(diffs),
                max_abs=max((d[1] for d in diffs), default=0.0), max_rel=max((d[2] for d in diffs), default=0.0))


def main():
    frame = pd.read_csv(OUT / 'development.csv')
    portfolio = json.loads((OUT / 'portfolio.json').read_text())
    report = {}
    paths = [(c['target'], ROOT / c['candidate'], ROOT / c['baseline']) for c in portfolio['targets']]
    paths.append(('starter(SMARCA2)', OUT / 'starter.json', OUT / 'baselines/SMARCA2.json'))
    idx = frame.set_index('model_id')
    for name, cpath, bpath in paths:
        d = json.loads(cpath.read_text()); ref = json.loads(bpath.read_text()); target = d['target']
        y = []; p = []; refs = {k: [] for k in ('mean', 'lineage', 'rule', 'strong_linear')}; lin = []; counts = []
        for row, exp in zip(d['folds'], ref['folds']):
            test = idx.loc[row['test_ids']].reset_index()
            y.extend(test['y:' + target]); p.extend(predict(row['model'], test)); lin.extend(test.lineage)
            counts.append(len(row['model'].get('features', [])))
            for k in refs: refs[k].extend(predict(exp['models'][k], test))
        report[name] = dict(native=compare(d['metrics'], native(y, p, refs, lin, counts)),
                            exact=compare(d['metrics'], exact(y, p, refs, lin, counts)))
    with open(sys.argv[2], 'w', newline='\n') as fh:
        fh.write(json.dumps(report, indent=2) + '\n')
    for k, v in report.items():
        print(k, 'native', v['native'], '| exact', v['exact'])


if __name__ == '__main__':
    main()
