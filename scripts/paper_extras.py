"""Additional manuscript tables and figures, computed only from released data and raw outputs.

Reads edgetrust-ml data/results (dataset, raw offline predictions, raw trust sweeps) and the raw
simulator logs in results/raw/simulation. Writes results/paper_extras.json and figures in results/.
"""
import glob
import json
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import auc, precision_recall_curve, roc_curve

CORE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ML = os.path.join(os.path.dirname(CORE), 'edgetrust-ml')
OUT = os.path.join(CORE, 'results')
sys.path.insert(0, os.path.join(CORE, 'scripts'))
sys.path.insert(0, os.path.join(ML, 'scripts'))
from evaluate_simulation import A_MAX, ATTACKS, EPS_D, HEADING_MAX, V_MAX  # noqa: E402
from features import FEATURES  # noqa: E402

SEEDS = [42, 7, 1234, 2024, 31337]
MODELS = ['Random_Forest', 'LightGBM', 'Decision_Tree', 'AdaBoost', 'Logistic_Regression']


def invariants(d):
    dt = d['beacon_interval'].values
    return {'speed > v_max': d['speed'].values > V_MAX,
            '|accel| > a_max': np.abs(d['acceleration'].values) > A_MAX,
            'displacement residual': (d['has_previous'].values == 1) & (d['displacement_residual'].values > 0.5 * A_MAX * dt ** 2 + EPS_D),
            'heading mismatch': d['heading_motion_diff'].values > HEADING_MAX}


def rates(y, f):
    tp = int((f & (y == 1)).sum()); fp = int((f & (y == 0)).sum())
    fn = int((~f & (y == 1)).sum()); tn = int((~f & (y == 0)).sum())
    p = tp / max(1, tp + fp); r = tp / max(1, tp + fn)
    return {'precision': p * 100, 'recall': r * 100, 'f1': 2 * p * r / max(1e-12, p + r) * 100,
            'false_alarm_rate': fp / max(1, fp + tn) * 100}


def ema(p, keys, alpha, t_block, t0=0.5):
    out = np.zeros(len(p), dtype=bool); last = {}
    for i, (k, e) in enumerate(zip(keys, 1.0 - p)):
        t = alpha * last.get(k, t0) + (1 - alpha) * e
        last[k] = t; out[i] = t < t_block
    return out


def first_flag_delays(keys, y, flag):
    d = pd.DataFrame({'k': keys, 'y': y, 'f': flag})
    res = []
    for _, g in d[d.y == 1].groupby('k', sort=False):
        hit = np.flatnonzero(g.f.values)
        res.append(int(hit[0]) + 1 if len(hit) else np.inf)
    return np.array(res, dtype=float)


def main():
    rep = {}
    df = pd.read_csv(os.path.join(ML, 'data', 'edgetrust_dataset.csv.gz'))
    sim = pd.concat([pd.read_csv(f).assign(config=f.split(os.sep)[-3], seed=f.split(os.sep)[-2])
                     for f in sorted(glob.glob(os.path.join(OUT, 'raw', 'simulation', '*', '*', 'rsu_messages.csv.gz')))])
    sim['attack'] = sim['attack_type'].map(ATTACKS).fillna('Benign')
    ys = (sim['attack_type'] > 0).astype(int).values

    # 1. dataset composition
    comp = df.groupby(['attack_name', 'traffic_density']).agg(messages=('is_malicious', 'size'), malicious=('is_malicious', 'sum')).reset_index()
    rep['dataset_composition'] = {
        'by_attack_density': comp.to_dict('records'),
        'trajectories_by_density': df.groupby('traffic_density').trajectory_id.nunique().to_dict(),
        'simulations_by_density': df.groupby('traffic_density').simulation_id.nunique().to_dict(),
        'messages_by_density': df.groupby('traffic_density').size().to_dict(),
        'malicious_by_density': df.groupby('traffic_density').is_malicious.sum().astype(int).to_dict(),
        'malicious_by_attacker_probability': df.groupby('attacker_probability').is_malicious.mean().mul(100).round(2).to_dict()}

    # 2-4. pooled offline predictions
    meta = df[['simulation_id', 'traffic_density', 'attacker_probability']].drop_duplicates('simulation_id')
    preds = pd.concat([pd.read_csv(os.path.join(ML, 'results', 'raw', 'offline_benchmark', f'seed_{s}', 'predictions.csv.gz')).assign(seed=s) for s in SEEDS])
    preds = preds.merge(meta, on='simulation_id', how='left')
    y = preds['is_malicious'].values
    rep['confusion_matrices_pooled'] = {}
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.8))
    for m in MODELS:
        f = preds[m].values >= 0.5
        rep['confusion_matrices_pooled'][m] = {'tn': int((~f & (y == 0)).sum()), 'fp': int((f & (y == 0)).sum()),
                                               'fn': int((~f & (y == 1)).sum()), 'tp': int((f & (y == 1)).sum())}
        fpr, tpr, _ = roc_curve(y, preds[m].values); pr, rc, _ = precision_recall_curve(y, preds[m].values)
        lab = m.replace('_', ' ')
        axs[0].plot(fpr, tpr, label=f'{lab} (AUC {auc(fpr, tpr):.3f})', lw=1.2)
        axs[1].plot(rc, pr, label=f'{lab} (AUC {auc(rc, pr):.3f})', lw=1.2)
    axs[0].plot([0, 1], [0, 1], 'k:', lw=0.8)
    axs[0].set(xlabel='False positive rate', ylabel='True positive rate', title='ROC (5 seeds pooled)', xlim=(0, 0.2))
    axs[1].set(xlabel='Recall', ylabel='Precision', title='Precision-recall (5 seeds pooled)', ylim=(0.5, 1.01))
    for a in axs:
        a.legend(fontsize=7, loc='lower right'); a.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'offline_roc_pr.png'), dpi=200); plt.close(fig)

    rf = preds['Random_Forest'].values >= 0.5
    rep['random_forest_by_density_and_probability'] = []
    for (dens, prob), g in preds.assign(f=rf).groupby(['traffic_density', 'attacker_probability']):
        r = rates(g.is_malicious.values, g.f.values.astype(bool))
        rep['random_forest_by_density_and_probability'].append({'density': dens, 'attacker_probability': prob,
                                                                'messages': len(g), **{k: round(v, 2) for k, v in r.items()}})

    # detection delay distribution (classifier only vs selected EMA)
    sel = json.load(open(os.path.join(ML, 'results', 'trust_evaluation.json')))['selected']
    keys = (preds['seed'].astype(str) + '_' + preds['node_id']).values
    order = np.lexsort((preds['rcv_time'].values, keys))
    p_rf = preds['Random_Forest'].values[order]; k_o = keys[order]; y_o = y[order]
    d_clf = first_flag_delays(k_o, y_o, p_rf >= 0.5)
    d_ema = first_flag_delays(k_o, y_o, ema(p_rf, k_o, sel['alpha'], sel['T_block']))
    rep['offline_first_flag_cdf'] = {name: {str(k): round(float(np.mean(d <= k) * 100), 2) for k in (1, 2, 3, 5, 10)}
                                     for name, d in (('classifier_only', d_clf), ('ema_selected', d_ema))}
    rep['offline_first_flag_cdf']['malicious_streams'] = int(len(d_clf))
    fig, ax = plt.subplots(figsize=(5, 3.2))
    ks = np.arange(1, 21)
    for name, d in (('classifier only', d_clf), (f"EMA alpha={sel['alpha']}, T_block={sel['T_block']}", d_ema)):
        ax.step(ks, [np.mean(d <= k) * 100 for k in ks], where='post', label=name)
    ax.set(xlabel='Malicious messages received (k)', ylabel='Attacker streams flagged by k (%)', ylim=(0, 100))
    ax.grid(alpha=0.3); ax.legend(fontsize=8); fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'offline_detection_delay_cdf.png'), dpi=200); plt.close(fig)

    # 5. trust heatmaps (test, mean over seeds)
    sw = pd.concat([pd.read_csv(os.path.join(ML, 'results', 'raw', 'trust_evaluation', f'seed_{s}', 'test_sweep_Random_Forest.csv')) for s in SEEDS])
    sw = sw[sw['mode'] == 'classifier_plus_trust'].groupby(['alpha', 'threshold']).mean(numeric_only=True).reset_index()
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.4))
    rep['trust_heatmap_test_mean'] = {}
    for a, col, title in ((axs[0], 'f1', 'F1 (%)'), (axs[1], 'false_isolation_rate', 'False isolation rate (%)')):
        piv = sw.pivot(index='alpha', columns='threshold', values=col)
        rep['trust_heatmap_test_mean'][col] = {f'{i:.1f}': {f'{j:.1f}': round(float(piv.loc[i, j]), 2) for j in piv.columns} for i in piv.index}
        im = a.imshow(piv.values, origin='lower', aspect='auto', cmap='viridis' if col == 'f1' else 'magma_r',
                      vmin=None if col == 'f1' else 0, vmax=None if col == 'f1' else 20)
        a.set_xticks(range(len(piv.columns))); a.set_xticklabels([f'{c:.1f}' for c in piv.columns])
        a.set_yticks(range(len(piv.index))); a.set_yticklabels([f'{c:.1f}' for c in piv.index])
        a.set(xlabel='T_block', ylabel='alpha', title=title)
        for i in range(piv.shape[0]):
            for j in range(piv.shape[1]):
                a.text(j, i, f'{piv.values[i, j]:.1f}', ha='center', va='center', fontsize=6,
                       color='white' if (col == 'f1' and piv.values[i, j] < 90) or (col != 'f1' and piv.values[i, j] > 10) else 'black')
        fig.colorbar(im, ax=a, fraction=0.046)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'trust_heatmap.png'), dpi=200); plt.close(fig)

    # 7. kinematic rule and its invariants, VeReMi vs simulator
    yv = df['is_malicious'].values
    inv_v, inv_s = invariants(df), invariants(sim)
    rule_v = np.logical_or.reduce(list(inv_v.values())); rule_s = np.logical_or.reduce(list(inv_s.values()))
    rep['kinematic_rule_veremi_all'] = {k: round(v, 2) for k, v in rates(yv, rule_v).items()}
    rep['kinematic_rule_sim_all'] = {k: round(v, 2) for k, v in rates(ys, rule_s).items()}
    rep['kinematic_invariant_trigger_pct'] = {
        'veremi': {a: {n: round(float(f[(df.attack_name == a).values].mean() * 100), 2) for n, f in inv_v.items()}
                   | {'any': round(float(rule_v[(df.attack_name == a).values].mean() * 100), 2)} for a in sorted(df.attack_name.unique())},
        'simulation': {a: {n: round(float(f[(sim.attack == a).values].mean() * 100), 2) for n, f in inv_s.items()}
                       | {'any': round(float(rule_s[(sim.attack == a).values].mean() * 100), 2)} for a in sorted(sim.attack.unique())}}

    # 8. feature distribution shift
    q = {}
    for name, d, lab in (('veremi', df, df['is_malicious']), ('simulation', sim, pd.Series(ys, index=sim.index))):
        for cls, mask in (('benign', lab.values == 0), ('malicious', lab.values == 1)):
            q[f'{name}_{cls}'] = {f: [round(float(x), 3) for x in np.percentile(d.loc[mask, f], [25, 50, 75])] for f in FEATURES}
    rep['feature_quartiles'] = q
    fig, axs = plt.subplots(1, 4, figsize=(11, 2.8))
    for a, f, xl in zip(axs, ['speed', 'signal_strength', 'claimed_distance', 'displacement_residual'],
                        [(0, 40), (-100, -20), (0, 800), (0, 60)]):
        for name, d, lab, ls in (('VeReMi', df, yv, '-'), ('Veins', sim, ys, '--')):
            for cls, c in ((0, 'tab:blue'), (1, 'tab:red')):
                v = np.sort(d.loc[lab == cls, f].values)
                a.plot(v, np.linspace(0, 1, len(v)), ls, color=c, lw=1.1, label=f"{name} {'malicious' if cls else 'benign'}")
        a.set(xlim=xl, xlabel=f.replace('_', ' '), ylabel='ECDF' if f == 'speed' else None); a.grid(alpha=0.3)
    axs[0].legend(fontsize=6); fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'feature_shift_ecdf.png'), dpi=200); plt.close(fig)

    # 9. RSU load from simulator logs
    sim['sec'] = np.floor(sim['rcv_time']).astype(int)
    load = sim.groupby(['config', 'seed', 'rsu_id', 'sec']).size()
    rep['rsu_messages_per_second'] = {c: {'mean': round(float(g.mean()), 2), 'p99': round(float(np.percentile(g, 99)), 1), 'max': int(g.max())}
                                     for c, g in load.groupby(level='config')}
    rep['sim_messages_by_attack'] = sim.groupby('attack').size().astype(int).to_dict()
    rep['sim_streams'] = int(sim.groupby(['config', 'seed', 'rsu_id', 'sender_id']).ngroups)
    rep['sim_malicious_streams'] = int(sim[ys == 1].groupby(['config', 'seed', 'rsu_id', 'sender_id']).ngroups)
    rep['sim_messages_per_stream_median'] = float(sim.groupby(['config', 'seed', 'rsu_id', 'sender_id']).size().median())
    rep['veremi_messages_per_stream_median'] = float(df.groupby('node_id').size().median())
    json.dump(rep, open(os.path.join(OUT, 'paper_extras.json'), 'w'), indent=1, default=str)
    print('done')


if __name__ == '__main__':
    main()
