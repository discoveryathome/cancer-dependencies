"""Controls for the proposed platform-tolerant compact-candidate replay (src/readiness_replay.py)."""
import copy, json, math, sys, tempfile
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'src'))
import readiness as r
import readiness_replay as rr

CANDIDATES = [c['candidate'] for c in json.loads((r.OUT / 'portfolio.json').read_text())['targets']]


@pytest.mark.parametrize('candidate', CANDIDATES)
def test_all_saved_candidates_replay_within_tolerance(candidate):
    res = rr.verify(ROOT / candidate)
    assert res['valid'] and res['drift_vs_saved']['metrics'][1] <= 1e-14


def test_starter_refit_replays_within_tolerance():
    assert rr.verify(r.OUT / 'starter.json', refit=True)['valid']


def test_same_within_unit_controls():
    x = 0.054810260965417
    assert rr.same_within(x, math.nextafter(x, 1.0))
    assert rr.same_within({'a': [1, 'b', None, x]}, {'a': [1, 'b', None, x * (1 + 1e-15)]})
    rejects = [(x, x + 1e-9), (1, 1.0), (True, 1), (None, 0.0), (math.inf, math.inf), (math.nan, math.nan),
               (x, math.inf), ([x], [x, x]), ({'a': x}, {'b': x}), ('s', 'S'), ([x, 0.1], [0.1, x]), (1.0, '1.0')]
    import numpy as np
    rejects.append((np.str_('Lung'), 'Lung'))  # raw types differ; verify() compares the JSON-normalized form
    for a, b in rejects:
        assert not rr.same_within(a, b), (a, b)
        assert not rr.same_within(b, a), (b, a)  # symmetric


def test_mutation_controls_are_not_vacuous():
    # Guard: the unmutated package must pass, or every rejection below proves nothing.
    assert rr.verify(r.OUT / 'candidates/SMARCA2.json')['valid']


def _mutations(original):
    out = {}
    def mut(name, fn):
        bad = copy.deepcopy(original); fn(bad); out[name] = bad
    mut('metric +1e-9 (above tolerance)', lambda d: d['metrics'].__setitem__('mse', d['metrics']['mse'] + 1e-9))
    mut('metric mse=0', lambda d: d['metrics'].__setitem__('mse', 0.))
    mut('skill shifted 1e-6', lambda d: d['metrics']['skill_vs'].__setitem__('strong_linear', d['metrics']['skill_vs']['strong_linear'] + 1e-6))
    mut('nonfinite mse', lambda d: d['metrics'].__setitem__('mse', math.inf))
    mut('nan lineage mse', lambda d: d['metrics']['lineages'][0].__setitem__('mse', math.nan))
    mut('n off by one', lambda d: d['metrics'].__setitem__('n', d['metrics']['n'] + 1))
    mut('n as float', lambda d: d['metrics'].__setitem__('n', float(d['metrics']['n'])))
    mut('max_features as bool', lambda d: d['metrics'].__setitem__('max_features', True))
    mut('lineage dropped', lambda d: d['metrics']['lineages'].pop())
    mut('lineages reordered', lambda d: d['metrics']['lineages'].reverse())
    mut('lineage label changed', lambda d: d['metrics']['lineages'][0].__setitem__('lineage', 'Other'))
    mut('extra metric key', lambda d: d['metrics'].__setitem__('extra', 0.0))
    mut('skill reference removed', lambda d: d['metrics']['skill_vs'].pop('mean'))
    mut('fold dropped', lambda d: d['folds'].pop())
    mut('test ids swapped', lambda d: d['folds'][0].__setitem__('test_ids', d['folds'][1]['test_ids']))
    mut('outcome as feature', lambda d: d['folds'][0]['model']['features'].__setitem__(0, 'y:SMARCA2'))
    mut('zero scale', lambda d: d['folds'][0]['model']['scale'].__setitem__(0, 0.))
    mut('wrong train groups', lambda d: d['folds'][0].__setitem__('train_groups', d['folds'][1]['train_groups']))
    mut('wrong lock binding', lambda d: d.__setitem__('development_lock_sha256', '0' * 64))
    return out


def test_structural_nonfinite_and_material_mutations_reject():
    original = json.loads((r.OUT / 'candidates/SMARCA2.json').read_text())
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / 'bad.json'
        for name, bad in _mutations(original).items():
            p.write_text(json.dumps(bad))  # json.dumps writes Infinity/NaN, which json.loads accepts
            with pytest.raises(ValueError):
                rr.verify(p)


def test_refit_rejects_consistently_rescored_forgery_and_small_material_shift():
    _, frame, _ = r.load_development(); ref = json.loads((r.OUT / 'baselines/SMARCA2.json').read_text())
    for shift in (.01, 1e-9):
        d = json.loads((r.OUT / 'starter.json').read_text()); d['folds'][0]['model']['intercept'] += shift
        d['metrics'] = r.summarize(frame, 'SMARCA2', d['folds'], ref['folds'])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.json'; path.write_text(json.dumps(d))
            assert rr.verify(path)['valid']
            with pytest.raises(ValueError, match='refit differs'):
                rr.verify(path, refit=True)


def test_refit_rejects_changed_discrete_choice():
    _, frame, _ = r.load_development(); ref = json.loads((r.OUT / 'baselines/SMARCA2.json').read_text())
    d = json.loads((r.OUT / 'starter.json').read_text()); m = d['folds'][0]['model']
    m['alpha'] = 10 if m['alpha'] != 10 else 100
    d['metrics'] = r.summarize(frame, 'SMARCA2', d['folds'], ref['folds'])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'bad.json'; path.write_text(json.dumps(d))
        with pytest.raises(ValueError, match='refit differs'):
            rr.verify(path, refit=True)
