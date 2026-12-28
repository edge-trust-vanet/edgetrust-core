# EdgeTrust-Veins: datasheet

EdgeTrust-Veins is a **simulated** VANET misbehavior-detection dataset. Every row is one basic
safety message (BSM) received by a roadside unit (RSU) in an OMNeT++/Veins/SUMO simulation, with
the receiver-observable features used by EdgeTrust and the ground-truth attack type of the sender.
It contains no real-world vehicle data.

Row counts, run counts, per-attack counts and the SHA-256 of the data file are in
[`manifest.json`](manifest.json), produced by `scripts/build_veins_dataset.py`.

## Motivation
VeReMi v1 contains only position/speed falsification. Models trained on it miss replay, delay,
Sybil, flooding and blackhole attacks when they are scored on RSU logs (see the paper). This
dataset provides labelled RSU-side messages for 16 attack types in four traffic densities, so
detectors can be trained and tested on the same attack catalogue and receiver geometry.

## Composition
| Split | Configs | Repetitions | Simulated time | Use |
|---|---|---|---|---|
| `eval`  | `Eval_Sparse`, `Eval_Medium`, `Eval_Dense`, `Eval_RushHour` | 0–4 | 120 s | evaluation runs reported in the paper |
| `train` | `Dataset_Sparse`, `Dataset_Medium`, `Dataset_Dense`, `Dataset_RushHour` | 5–24 | 300 s | additional runs for training |

Both splits use identical settings apart from the simulated time. OMNeT++ derives the random
number seeds from the repetition number, so the two splits share no run.

| `scenario` value | Configs | SUMO launch file | Vehicles |
|---|---|---|---|
| `veh16` | `*_Medium` | `fourway.launchd.xml` | 16 |
| `veh70` | `*_Sparse` | `fourway_sparse.launchd.xml` | 70 |
| `rushhour_veh202` | `*_RushHour` | `fourway_rush_hour.launchd.xml` | ≈202 |
| `veh220` | `*_Dense` | `fourway_dense.launchd.xml` | ≈220 |

The config names are historical: `*_Medium` uses the smallest traffic file.

## Columns
| Column | Meaning |
|---|---|
| `split`, `scenario`, `run` | provenance (`run` = `<config>_r<repetition>`) |
| `rsu_id`, `sender_id`, `sequence_number`, `rcv_time` | identifiers and reception time. **Not model inputs.** |
| `speed`, `acceleration` | claimed speed (m/s) and acceleration (m/s²) in the BSM |
| `beacon_interval` | time since the previous BSM of this sender at this RSU (s), 0 for the first |
| `packet_drop_ratio` | share of missing sequence numbers in this sender's stream |
| `reception_delay_ms` | reception time minus BSM timestamp (ms) |
| `signal_strength` | received power (dBm) |
| `claimed_distance` | distance between the RSU and the claimed position (m) |
| `displacement_residual` | distance between the claimed position and the one predicted from the previous BSM (m) |
| `heading_motion_diff` | angle between claimed heading and the direction of claimed motion (rad) |
| `has_previous` | 1 if the stream has a previous BSM |
| `attack_type`, `attack_name` | ground truth of the sender (0 = Benign). **Label only.** |
| `is_malicious` | `attack_type > 0` |

Features use only the current and previous BSM of the same (RSU, sender) stream. No feature is
computed from the label.

## Collection process
- Simulators: OMNeT++ 6.4.0, Veins 5.2 (`c5b4d7c`), SUMO 1.12.0.
- Map: 300 m × 160 m four-way intersection with traffic lights, 4 fixed RSUs.
- Radio: IEEE 802.11p / 1609.4 control channel, 20 mW, 6 Mbit/s, 85 m max. interference distance.
- Beacons: 1 s interval.
- Attackers: each vehicle independently with probability 0.25; attack type drawn uniformly from
  the 16 types below (OMNeT++ RNG, so assignment varies per repetition).
- Logging: `EdgeTrustRSUApp` writes one row per received BSM (`rsu_messages.csv.gz` per run).

| id | Attack | Falsification |
|---|---|---|
| 1 | ConstPosOffset | position + (±28, ±22) m |
| 2 | RandomPosOffset | position ± 20–69 m per axis, new each beacon |
| 3 | PosMirroring | position 16 m perpendicular to heading |
| 4 | ConstSpeedOffset | speed + 12 m/s |
| 5 | RandomSpeedOffset | speed ± 4–8 m/s, new each beacon |
| 6 | ZeroSpeedReport | speed 0 |
| 7 | SuddenStop | position frozen, speed 0 |
| 8 | SuddenConstSpeed | speed frozen at attack onset |
| 9 | ReversedHeading | heading + 180° |
| 10 | FeignedBraking | acceleration inverted and amplified |
| 11 | AccelMultiplication | acceleration × 3.5 |
| 12 | DoSFlood | 16 beacons/s instead of 1 |
| 13 | SybilPhantom | four rotating identities, position jitter 3–5.5 m |
| 14 | DataReplay | content of the beacon sent three beacons earlier |
| 15 | TimeDelay | delayed timestamp |
| 16 | Blackhole | 70% of own beacons not sent |

## Regeneration
```bash
# in edgetrust-core, with Veins built at ~/sim/veins and the EdgeTrust example installed
VEINS_DIR=~/sim/veins bash scripts/run_simulation_campaign.sh               # Eval_*, repetitions 0..4
VEINS_DIR=~/sim/veins CONFIGS="Dataset_Sparse Dataset_Medium Dataset_Dense Dataset_RushHour" \
  RUNS="5..24" OUT_ROOT=results/raw/edgetrust_veins_dataset bash scripts/run_simulation_campaign.sh
python3 scripts/build_veins_dataset.py
```

## Leakage controls
- No identifier, time, or label column is a model feature.
- `scripts/veins_dataset_leakage.py` → [`leakage_check.json`](leakage_check.json): the train and eval
  splits share no run; the strongest single feature (beacon interval) has ROC-AUC 70.9% (train) and
  63.6% (eval); Random Forest trained on the train split with shuffled labels reaches 0.17% F1 on the
  eval split.
- `edgetrust-ml/scripts/sim_leakage_check.py`: shuffled labels, leave-one-scenario-out on the eval
  runs, 0.05–0.79% F1.

## Known limitations
- Simulated, one small intersection map, one radio configuration, no channel congestion.
- DataReplay and TimeDelay arrive exactly 3.0 s after their timestamp because of how they are
  implemented; detectors can exploit this, and an attacker forging fresh timestamps would not
  show it.
- FeignedBraking, AccelMultiplication and ReversedHeading change only BSM fields that the feature
  set does not read; they are undetectable with these features.
- Class balance: DoSFlood senders transmit 16 beacons/s, so DoSFlood rows are about half of all
  malicious rows; weight or subsample per attack if a balanced attack mix is needed.
- Streams are short (median 16 messages per stream in the evaluation runs); no pseudonym changes.
- Labels are per sender: every BSM of an attacker is labelled malicious, including BSMs whose
  content an attack such as Blackhole leaves unchanged.

## License and citation
This dataset is released under the Creative Commons Attribution 4.0 International (CC BY 4.0)
license at https://doi.org/10.5281/zenodo.25711588 (all versions:
https://doi.org/10.5281/zenodo.25711587). When using EdgeTrust-Veins, please cite both this
Zenodo record and the accompanying EdgeTrust-VANET manuscript (`M. Mounik Sai et al.,
"EdgeTrust-VANET combines hierarchical trust management and kinematic filtering to detect
insider misbehavior in vehicular networks"`).
