"""Leakage checks on the packaged EdgeTrust-Veins dataset (dataset/edgetrust_veins.csv.gz).

single-feature ROC-AUC per split; run overlap between splits; Random Forest trained on the
train split with shuffled labels (300k-row sample) and scored on the eval split.
Output: dataset/leakage_check.json
"""
import json
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score, roc_auc_score

CORE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEATURES = ['speed', 'acceleration', 'beacon_interval', 'packet_drop_ratio', 'reception_delay_ms',
            'signal_strength', 'claimed_distance', 'displacement_residual', 'heading_motion_diff', 'has_previous']


def auc(y, x):
    a = roc_auc_score(y, x)
    return round(float(max(a, 1 - a)) * 100, 2)


def main():
    d = pd.read_csv(os.path.join(CORE, 'dataset', 'edgetrust_veins.csv.gz'))
    tr, ev = d[d.split == 'train'], d[d.split == 'eval']
    rep = {'shared_runs': sorted(set(tr.run) & set(ev.run)),
           'single_feature_auc': {s: {f: auc(g.is_malicious, g[f]) for f in FEATURES} for s, g in (('train', tr), ('eval', ev))}}
    sub = tr.sample(300000, random_state=42)
    rf = RandomForestClassifier(n_estimators=200, max_depth=16, min_samples_leaf=2, n_jobs=-1, random_state=42)
    rf.fit(sub[FEATURES].values, np.random.default_rng(42).permutation(sub.is_malicious.values))
    p = rf.predict_proba(ev[FEATURES].values)[:, 1]
    rep['shuffled_label_train_to_eval'] = {'f1': round(f1_score(ev.is_malicious, p >= 0.5, zero_division=0) * 100, 2),
                                           'roc_auc': round(roc_auc_score(ev.is_malicious, p) * 100, 2)}
    json.dump(rep, open(os.path.join(CORE, 'dataset', 'leakage_check.json'), 'w'), indent=1)
    print(json.dumps(rep, indent=1))


if __name__ == '__main__':
    main()
