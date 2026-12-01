"""Platform-tolerant replay of readiness compact-candidate packages.

Proposal, not an accepted verifier change. `readiness.verify` compares recomputed
float metrics (and refit models) with the saved ones by exact equality, so saved
packages built on one platform are rejected on another when the last bits of
floating-point sums differ (observed <= 5e-16 absolute; see
research/replay-tolerance-20261201/). `readiness.py` and `core.py` are bound by
hash (readiness manifest, development lock) and are deliberately not modified:
this module repeats every check of `readiness.verify`, in the same order, with
one change. Recomputed values are compared with `same_within`: types, keys,
lengths, order, integers, strings and None exactly; floats must be finite on
both sides and agree under the symmetric `math.isclose` bound below.
"""
import argparse, json, math, pathlib
import readiness as r
from core import dumps, sha256

REL_TOL = 1e-12
ABS_TOL = 1e-12


def same_within(actual, expected, rel_tol=REL_TOL, abs_tol=ABS_TOL):
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, dict):
        return actual.keys() == expected.keys() and all(same_within(actual[k], expected[k], rel_tol, abs_tol) for k in actual)
    if isinstance(actual, list):
        return len(actual) == len(expected) and all(same_within(a, b, rel_tol, abs_tol) for a, b in zip(actual, expected))
    if isinstance(actual, float):
        return (math.isfinite(actual) and math.isfinite(expected)
                and math.isclose(actual, expected, rel_tol=rel_tol, abs_tol=abs_tol))
    return actual == expected


def float_drift(actual, expected):
    """(differing float leaves, max absolute difference) for two trees with identical structure."""
    if isinstance(actual, dict):
        parts = [float_drift(actual[k], expected[k]) for k in actual]
    elif isinstance(actual, list):
        parts = [float_drift(a, b) for a, b in zip(actual, expected)]
    elif isinstance(actual, float):
        return (int(actual != expected), abs(actual - expected))
    else:
        return (0, 0.0)
    return (sum(p[0] for p in parts), max((p[1] for p in parts), default=0.0))


def verify(file, refit=False):
    cfg, frame, lock = r.load_development(); d = json.loads(pathlib.Path(file).read_text()); target = d.get('target')
    if target not in cfg['targets'] or d.get('version') != 'compact-development-v1': raise ValueError('Wrong target/version')
    if d.get('development_lock_sha256') != sha256(r.OUT / 'development-lock.json'): raise ValueError('Wrong development binding')
    portfolio = json.loads((r.OUT / 'portfolio.json').read_text()); card = next(c for c in portfolio['targets'] if c['target'] == target)
    refpath = r.ROOT / card['baseline']
    if sha256(refpath) != card['baseline_sha256']: raise ValueError('Reference artifact changed')
    ref = json.loads(refpath.read_text()); expected = r.summarize(frame, target, d['folds'], ref['folds'])
    # Compare in saved (JSON) form: summarize returns numpy.str_ lineage labels, which the
    # exact verifier treats as equal to str; dumps also rejects nonfinite values (ValueError).
    saved_form = json.loads(dumps(expected))
    if not same_within(d.get('metrics'), saved_form): raise ValueError('Candidate metrics/completeness mismatch')
    drift = {'metrics': float_drift(d['metrics'], saved_form), 'refit': None}
    if refit:
        import compact_candidate
        if d.get('candidate_source_sha256') != sha256(r.ROOT / 'src/compact_candidate.py'): raise ValueError('Candidate source binding changed')
        n = 0; worst = 0.0
        for row in d['folds']:
            tr = frame[frame.group.isin(row['train_groups'])].reset_index(drop=True)
            model = json.loads(dumps(compact_candidate.fit(tr, tr['y:' + target].to_numpy(float), target, cfg)))
            if not same_within(model, row['model']): raise ValueError('Training-fold refit differs')
            k, m = float_drift(model, row['model']); n += k; worst = max(worst, m)
        drift['refit'] = (n, worst)
    return dict(valid=True, target=target, tolerance={'rel_tol': REL_TOL, 'abs_tol': ABS_TOL},
                drift_vs_saved=drift, **expected,
                interpretation='Replay within a declared float tolerance; exploratory development comparison only. Not scientific acceptance.')


def verify_all():
    out = []
    for c in json.loads((r.OUT / 'portfolio.json').read_text())['targets']:
        res = verify(r.ROOT / c['candidate'])
        out.append({'package': c['candidate'], 'drift_vs_saved': res['drift_vs_saved']})
    res = verify(r.OUT / 'starter.json', refit=True)
    out.append({'package': 'research/readiness-20261021/starter.json', 'refit': True, 'drift_vs_saved': res['drift_vs_saved']})
    return {'valid': True, 'packages': out, 'tolerance': {'rel_tol': REL_TOL, 'abs_tol': ABS_TOL}}


def main():
    p = argparse.ArgumentParser(); p.add_argument('action', choices=['verify', 'all']); p.add_argument('--candidate'); p.add_argument('--refit', action='store_true'); a = p.parse_args()
    if a.action == 'all':
        print(dumps(verify_all()))
    else:
        if not a.candidate: p.error('--candidate required')
        print(dumps(verify(a.candidate, a.refit)))


if __name__ == '__main__':
    main()
