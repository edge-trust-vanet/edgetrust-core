#!/usr/bin/env python3
"""Scores the RSU message logs of the Veins campaign with the VeReMi-trained models.

Input  : results/raw/simulation/<config>/seed_<r>/{rsu_messages.csv.gz, scalars.sca.gz}
         (written by scripts/run_simulation_campaign.sh)
         edgetrust-ml models (models/unified_*.pkl, trained on VeReMi only; seed 42)
Output : results/simulation_evaluation.json, results/simulation_detection_by_density.png

Each RSU logs every beacon it receives with the 10 model features, computed from
received messages only. The attack type carried in the simulated message is used
only as ground truth here. The models were trained on VeReMi and never saw this
road network, so these numbers measure transfer to an unseen map and attack set.
"""

import argparse
import json
import gzip
import os
import sys

import joblib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

CORE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(CORE_DIR, 'results', 'raw', 'simulation')
OUT = os.path.join(CORE_DIR, 'results')
CONFIGS = ['Eval_Sparse', 'Eval_Medium', 'Eval_Dense', 'Eval_RushHour']
MODELS = ['Random_Forest', 'AdaBoost', 'LightGBM', 'Logistic_Regression', 'Decision_Tree']
ATTACKS = {1: 'ConstPosOffset', 2: 'RandomPosOffset', 3: 'PosMirroring', 4: 'ConstSpeedOffset',
           5: 'RandomSpeedOffset', 6: 'ZeroSpeedReport', 7: 'SuddenStop', 8: 'SuddenConstSpeed',
           9: 'ReversedHeading', 10: 'FeignedBraking', 11: 'AccelMultiplication', 12: 'DoSFlood',
           13: 'SybilPhantom', 14: 'DataReplay', 15: 'TimeDelay', 16: 'Blackhole'}
T0 = 0.5
# Vehicle-side kinematic limits (paper Table "system notations"); applied here to the
# logged features of every received beacon, i.e. offline on the simulator logs.
V_MAX, A_MAX, EPS_D, HEADING_MAX = 50.0, 8.0, 3.54, 90.0


def kinematic_flags(d):
    dt = d['beacon_interval'].values
    return ((d['speed'].values > V_MAX) | (np.abs(d['acceleration'].values) > A_MAX)
            | ((d['has_previous'].values == 1) & (d['displacement_residual'].values > 0.5 * A_MAX * dt ** 2 + EPS_D))
            | (d['heading_motion_diff'].values > HEADING_MAX)).astype(int)


def detection_delay(d, y, flag):
    """Per malicious (RSU, sender) stream: malicious beacons received before the first flag."""
    out, missed = [], 0
    tmp = pd.DataFrame({'k': d['rsu_id'].astype(str).values + '_' + d['sender_id'].astype(str).values, 'y': y, 'f': flag})
    for _, g in tmp[tmp.y == 1].groupby('k', sort=False):
        hit = np.flatnonzero(g.f.values)
        if len(hit):
            out.append(int(hit[0]))
        else:
            missed += 1
    return {'streams': len(out) + missed, 'never_flagged': missed,
            'median_beacons': float(np.median(out)) if out else None,
            'mean_beacons': float(np.mean(out)) if out else None}


def network_stats(sca):
    node_mac = [m for m in sca if '.node[' in m and m.endswith('.mac1609_4')]
    node_app = [m for m in sca if '.node[' in m and m.endswith('.appl')]
    rsu_app = [m for m in sca if '.rsu[' in m and m.endswith('.appl')]
    tot = lambda mods, k: float(sum(sca[m].get(k, 0) for m in mods))
    return {'vehicles': len(node_app),
            'bsm_generated': tot(node_app, 'generatedBSMs'),
            'bsm_received_by_vehicles': tot(node_app, 'receivedBSMs'),
            'bsm_received_by_rsus': tot(rsu_app, 'receivedBSMs'),
            'mac_collisions': tot(node_mac, 'collisions:count') if any('collisions:count' in sca[m] for m in node_mac) else tot(node_mac, 'RXTXLostPackets'),
            'snir_lost_packets': tot(node_mac, 'SNIRLostPackets'),
            'channel_busy_mean_pct': float(np.mean([sca[m].get('channelBusy:timeavg', 0) for m in node_mac]) * 100) if node_mac else 0.0}


def parse_sca(path):
    out = {}
    for line in gzip.open(path, 'rt'):
        if line.startswith('scalar '):
            parts = line.split()
            out.setdefault(parts[1], {})[parts[2]] = float(parts[3])
    return out


def ema_flags(df, p, alpha, t_block):
    """Trust per (RSU, sender) stream in reception order; flagged if T < T_BLOCK."""
    t = np.empty(len(df))
    key = (df['rsu_id'].astype(str) + '_' + df['sender_id'].astype(str)).values
    prev, last = T0, None
    for i in range(len(df)):
        if key[i] != last:
            prev, last = T0, key[i]
        prev = alpha * prev + (1 - alpha) * (1 - p[i])
        t[i] = prev
    return (t < t_block).astype(int)


def attack_rows(d, flag, model, mode, cfg, seed):
    """Share of messages flagged per ground-truth attack type (Benign = attack_type 0)."""
    return [{'model': model, 'mode': mode, 'config': cfg, 'seed': seed, 'attack': ATTACKS.get(a, 'Benign'),
             'messages': len(g), 'flagged_pct': g.f.mean() * 100}
            for a, g in pd.DataFrame({'a': d['attack_type'].values, 'f': flag}).groupby('a')]


def rates(y, flag):
    tp = int(((flag == 1) & (y == 1)).sum()); fp = int(((flag == 1) & (y == 0)).sum())
    fn = int(((flag == 0) & (y == 1)).sum()); tn = int(((flag == 0) & (y == 0)).sum())
    prec = tp / max(1, tp + fp); rec = tp / max(1, tp + fn)
    return {'accuracy': (tp + tn) / max(1, len(y)) * 100, 'precision': prec * 100, 'recall': rec * 100,
            'f1': 2 * prec * rec / max(1e-12, prec + rec) * 100,
            'false_alarm_rate': fp / max(1, fp + tn) * 100, 'missed_attack_rate': fn / max(1, fn + tp) * 100}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ml-dir', default=os.path.join(os.path.dirname(CORE_DIR), 'edgetrust-ml'))
    ap.add_argument('--alpha', type=float, default=None)
    ap.add_argument('--t-block', type=float, default=None)
    args = ap.parse_args()
    trust_json = os.path.join(args.ml_dir, 'results', 'trust_evaluation.json')
    alpha, t_block = 0.7, 0.4
    if os.path.exists(trust_json):  # parameters chosen on VeReMi validation trajectories
        sel = json.load(open(trust_json)).get('selected', {})
        alpha, t_block = sel.get('alpha', alpha), sel.get('T_block', t_block)
    alpha = args.alpha if args.alpha is not None else alpha
    t_block = args.t_block if args.t_block is not None else t_block
    sys.path.insert(0, os.path.join(args.ml_dir, 'scripts'))
    from features import FEATURES
    scaler = joblib.load(os.path.join(args.ml_dir, 'models', 'unified_scaler.pkl'))
    models = {m: joblib.load(os.path.join(args.ml_dir, 'models', f'unified_{m}.pkl')) for m in MODELS}

    report = {'features': FEATURES, 'trust': {'alpha': alpha, 'T_block': t_block, 'T0': T0},
              'kinematic_rule': {'v_max': V_MAX, 'a_max': A_MAX, 'eps_d': EPS_D, 'heading_motion_max_deg': HEADING_MAX}, 'configs': {}}
    per_attack_rows = []
    for cfg in CONFIGS:
        seeds = sorted(d for d in os.listdir(os.path.join(RAW, cfg))) if os.path.isdir(os.path.join(RAW, cfg)) else []
        runs = []
        for sd in seeds:
            d = pd.read_csv(os.path.join(RAW, cfg, sd, 'rsu_messages.csv.gz')).sort_values(['rsu_id', 'sender_id', 'rcv_time'])
            sca = parse_sca(os.path.join(RAW, cfg, sd, 'scalars.sca.gz'))
            vehicles = [m for m in sca if '.node[' in m and m.endswith('.appl')]
            y = (d['attack_type'] > 0).astype(int).values
            X = scaler.transform(d[FEATURES].values)
            kin = kinematic_flags(d)
            run = {'seed_dir': sd, 'vehicles': len(vehicles), 'messages': int(len(d)),
                   'network': network_stats(sca),
                   'kinematic_rule_only': rates(y, kin),
                   'malicious_messages': int(y.sum()),
                   'attacker_vehicles': int(sum(sca[v].get('edgeTrust_isMalicious', 0) for v in vehicles)) if vehicles else None,
                   'models': {}}
            for name, model in models.items():
                p = model.predict_proba(X)[:, 1]
                clf = (p >= 0.5).astype(int)
                trust = ema_flags(d, p, alpha, t_block)
                run['models'][name] = {'classifier_only': rates(y, clf), 'classifier_plus_trust': rates(y, trust),
                                       'kinematic_rule_plus_classifier_plus_trust': rates(y, np.maximum(trust, kin)),
                                       'delay_classifier_only': detection_delay(d, y, clf),
                                       'delay_classifier_plus_trust': detection_delay(d, y, trust)}
                for mode, fl in (('classifier_only', clf), ('classifier_plus_trust', trust),
                                 ('kinematic_rule_plus_classifier_plus_trust', np.maximum(trust, kin))):
                    per_attack_rows += attack_rows(d, fl, name, mode, cfg, sd)
            per_attack_rows += attack_rows(d, kin, 'Kinematic_rule', 'rule_only', cfg, sd)
            runs.append(run)
        agg = {}
        for name in MODELS:
            agg[name] = {}
            for mode in ['classifier_only', 'classifier_plus_trust', 'kinematic_rule_plus_classifier_plus_trust']:
                agg[name][mode] = {k: {'mean': round(float(np.mean([r['models'][name][mode][k] for r in runs])), 2),
                                       'std': round(float(np.std([r['models'][name][mode][k] for r in runs], ddof=1)), 2) if len(runs) > 1 else 0.0}
                                   for k in runs[0]['models'][name][mode]} if runs else {}
        report['configs'][cfg] = {
            'repetitions': len(runs),
            'vehicles_mean': float(np.mean([r['vehicles'] for r in runs])) if runs else 0,
            'messages_mean': float(np.mean([r['messages'] for r in runs])) if runs else 0,
            'malicious_share_pct': float(np.mean([r['malicious_messages'] / max(1, r['messages']) * 100 for r in runs])) if runs else 0,
            'kinematic_rule_only': {k: {'mean': round(float(np.mean([r['kinematic_rule_only'][k] for r in runs])), 2),
                                        'std': round(float(np.std([r['kinematic_rule_only'][k] for r in runs], ddof=1)), 2) if len(runs) > 1 else 0.0}
                                    for k in runs[0]['kinematic_rule_only']} if runs else {},
            'network': {k: {'mean': round(float(np.mean([r['network'][k] for r in runs])), 3),
                            'std': round(float(np.std([r['network'][k] for r in runs], ddof=1)), 3) if len(runs) > 1 else 0.0}
                        for k in runs[0]['network']} if runs else {},
            'models': agg, 'runs': runs,
        }
        print(cfg, len(runs), 'runs', {m: agg[m]['classifier_only'].get('f1') for m in MODELS} if runs else '')
    pa = pd.DataFrame(per_attack_rows)
    if len(pa):
        pooled = lambda g: round(float(np.average(g.flagged_pct, weights=g.messages)), 2)
        rf = pa[(pa.model == 'Random_Forest') & (pa['mode'] == 'classifier_only')]
        report['random_forest_flagged_pct_by_attack'] = rf.groupby('attack').apply(pooled).to_dict()
        report['flagged_pct_by_attack'] = {
            m: {mode: g2.groupby('attack').apply(pooled).to_dict() for mode, g2 in g.groupby('mode')}
            for m, g in pa.groupby('model')}
        report['messages_by_attack'] = rf.groupby('attack').messages.sum().astype(int).to_dict()
    json.dump(report, open(os.path.join(OUT, 'simulation_evaluation.json'), 'w'), indent=2)

    cfgs = [c for c in CONFIGS if report['configs'][c]['repetitions']]
    fig, ax = plt.subplots(figsize=(7, 4))
    w = 0.8 / len(MODELS)
    for i, m in enumerate(MODELS):
        ax.bar(np.arange(len(cfgs)) + i * w, [report['configs'][c]['models'][m]['classifier_only']['f1']['mean'] for c in cfgs],
               w, yerr=[report['configs'][c]['models'][m]['classifier_only']['f1']['std'] for c in cfgs], capsize=2,
               label=m.replace('_', ' '))
    ax.set_xticks(np.arange(len(cfgs)) + 0.4 - w / 2)
    ax.set_xticklabels([c.replace('Eval_', '') + f"\n({report['configs'][c]['vehicles_mean']:.0f} vehicles)" for c in cfgs])
    ax.set_ylabel('F1, malicious messages (%)')
    ax.set_ylim(0, 100)
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'simulation_detection_by_density.png'), dpi=200)
    print('saved results/simulation_evaluation.json')


if __name__ == '__main__':
    main()
