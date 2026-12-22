"""Package the EdgeTrust-Veins dataset from the raw RSU message logs.

Inputs : results/raw/simulation/Eval_*/seed_*/rsu_messages.csv.gz           (evaluation split, 120 s runs)
         results/raw/edgetrust_veins_dataset/Dataset_*/seed_*/rsu_messages.csv.gz (training split, 300 s runs)
Output : dataset/edgetrust_veins.csv.gz and dataset/manifest.json (row counts, SHA-256, per-attack counts).
Each row is one BSM received by an RSU: the 10 model features, identifiers, and the ground-truth
attack type of the sender (evaluation only; never a model input).
"""
import glob
import hashlib
import json
import os

import pandas as pd

CORE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ATTACKS = {0: 'Benign', 1: 'ConstPosOffset', 2: 'RandomPosOffset', 3: 'PosMirroring', 4: 'ConstSpeedOffset',
           5: 'RandomSpeedOffset', 6: 'ZeroSpeedReport', 7: 'SuddenStop', 8: 'SuddenConstSpeed',
           9: 'ReversedHeading', 10: 'FeignedBraking', 11: 'AccelMultiplication', 12: 'DoSFlood',
           13: 'SybilPhantom', 14: 'DataReplay', 15: 'TimeDelay', 16: 'Blackhole'}
# config name -> traffic file; note that the *_Medium configs use the 16-vehicle file and *_Sparse the 70-vehicle file
SCENARIO = {'Sparse': 'veh70', 'Medium': 'veh16', 'Dense': 'veh220', 'RushHour': 'rushhour_veh202'}


def main():
    parts = []
    for split, pattern in (('eval', 'simulation/Eval_*'), ('train', 'edgetrust_veins_dataset/Dataset_*')):
        for f in sorted(glob.glob(os.path.join(CORE, 'results', 'raw', pattern, 'seed_*', 'rsu_messages.csv.gz'))):
            cfg, seed = f.split(os.sep)[-3], int(f.split(os.sep)[-2].split('_')[1])
            d = pd.read_csv(f)
            d.insert(0, 'split', split)
            d.insert(1, 'scenario', SCENARIO[cfg.split('_', 1)[1]])
            d.insert(2, 'run', f'{cfg}_r{seed}')
            parts.append(d)
    df = pd.concat(parts, ignore_index=True)
    df['attack_name'] = df['attack_type'].map(ATTACKS)
    df['is_malicious'] = (df['attack_type'] > 0).astype(int)
    out_dir = os.path.join(CORE, 'dataset'); os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, 'edgetrust_veins.csv.gz')
    import gzip
    with gzip.GzipFile(out, 'wb', mtime=0) as fh:
        fh.write(df.to_csv(index=False).encode())
    sha = hashlib.sha256(open(out, 'rb').read()).hexdigest()
    man = {'file': 'edgetrust_veins.csv.gz', 'sha256': sha, 'rows': len(df), 'columns': list(df.columns),
           'runs': int(df.run.nunique()), 'malicious_rows': int(df.is_malicious.sum()),
           'rows_by_split': df.split.value_counts().to_dict(),
           'runs_by_split': df.groupby('split').run.nunique().to_dict(),
           'rows_by_scenario_split': {f'{a}|{b}': int(n) for (a, b), n in df.groupby(['scenario', 'split']).size().items()},
           'rows_by_attack': df.attack_name.value_counts().to_dict(),
           'streams': int(df.groupby(['run', 'rsu_id', 'sender_id']).ngroups),
           'malicious_streams': int(df[df.is_malicious == 1].groupby(['run', 'rsu_id', 'sender_id']).ngroups)}
    json.dump(man, open(os.path.join(out_dir, 'manifest.json'), 'w'), indent=1)
    print(json.dumps(man, indent=1))


if __name__ == '__main__':
    main()
