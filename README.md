# EdgeTrust-VANET Core: Simulation and Evaluation

OMNeT++ 6 / Veins 5.2 / SUMO implementation of the EdgeTrust-VANET RSU, the simulation campaign, the scripts that score RSU message logs with the classifiers trained in [`edgetrust-ml`](https://github.com/edge-trust-vanet/edgetrust-ml), and the IEEE Access manuscript (`research_paper/`).

Every number in the manuscript is mapped to the script and output file that produce it in [`research_paper/evidence_map.md`](research_paper/evidence_map.md). The earlier headline numbers (23,970 records, 14 features, 97.45% accuracy, 1.85% FPR, 34.2% channel pruning, 0.38 µs inference, 67.49% packet delivery, scalability and ablation tables) are withdrawn. They came from a dataset with label-derived trust columns or from scripts that drew random numbers or evaluated formulas. Those scripts are kept under `archive/legacy/` for reference only.

## What is evaluated

| Part | Status | Result (see paper) |
|---|---|---|
| RSU classifier on VeReMi (10 causal features, trajectory split, 5 seeds) | measured | Random Forest F1 96.7 ± 0.5%, FAR 0.28% |
| EMA trust layer (alpha, T_block tuned on validation) | measured | benign senders ever flagged 5.6% -> 2.6% |
| Compiled C++ inference | measured | LR 17 ns, DT 24 ns, AdaBoost 62 ns, RF 15.5 µs per message |
| Transfer of the VeReMi models to Veins RSU logs (4 scenarios x 5 seeds, 16 attacks) | measured | F1 22-37% |
| Tier 1 kinematic rule on RSU logs | measured | F1 22-36%, FAR <= 0.02% |
| Tier 3 fog consensus, Tier 4 SDN routing | design only | no results reported |

## Simulator changes for the corrected evaluation

- `EdgeTrustRSUApp.cc` logs every received BSM with the ten features used in `edgetrust-ml` (`logObservedMessage`). The ground-truth attack type goes into the log for scoring only, and the RSU never reads it.
- RSUs no longer process their own `SAFETY_ADVISORY` broadcasts as vehicle beacons, which removes a feedback loop.
- `EdgeTrustVehicleApp.cc`, `scenarioMode = "random_mix"`: each vehicle is malicious with probability `maliciousRatio` and draws one of the 16 attacks uniformly, using OMNeT++ RNGs, so runs are reproducible per seed.
- `experiments/evaluation/` holds the four-way intersection scenario (4 RSUs, 85 m range) and the `Eval_Sparse/Medium/Dense/RushHour` configurations (5 repetitions, 120 s).

## Reproduce

Tested with Ubuntu 22.04, OMNeT++ 6.4.0, Veins 5.2 (`veins-5.2`, commit c5b4d7c), SUMO 1.12.0, g++ 11.4 and Python 3.10.12 (packages as in `edgetrust-ml/requirements.txt`).

```bash
# 0. Build OMNeT++ (./configure && make) and Veins (./configure && make), then the EdgeTrust simulation
export OMNETPP_ROOT=/path/to/omnetpp-6.4.0 VEINS_DIR=/path/to/veins
cd simulator/omnetpp/EdgeTrustSim && make && cd -

# 1. Simulation campaign: 4 configurations x 5 seeds -> results/raw/simulation/<config>/seed_<r>/
bash scripts/run_simulation_campaign.sh

# 2. Score the RSU logs with the seed-42 models and the trust parameters from edgetrust-ml
#    (needs edgetrust-ml/models/ and edgetrust-ml/results/trust_evaluation.json)
python scripts/evaluate_simulation.py     # -> results/simulation_evaluation.json, results/simulation_detection_by_density.png
python scripts/paper_extras.py            # -> results/paper_extras.json and extra manuscript figures (reads edgetrust-ml data and raw outputs)

# 3. Manuscript
cd research_paper && pdflatex EdgeTrust_VANET_IEEE_Access.tex && pdflatex EdgeTrust_VANET_IEEE_Access.tex
```

The raw message logs and OMNeT++ scalar files of the 20 runs are committed under `results/raw/simulation/`, so step 2 can be run without the simulator.

## Layout

```
simulator/omnetpp/EdgeTrustSim/   OMNeT++ modules (RSU, vehicle, fog, SDN controller), predictors
experiments/evaluation/           evaluation scenario, SUMO files, fourway.ini
scripts/run_simulation_campaign.sh, scripts/evaluate_simulation.py
results/                          simulation_evaluation.json, figure, raw logs
research_paper/                   manuscript, figures, evidence_map.md
archive/legacy/                   withdrawn scripts and results (reference only)
edgetrust-ml/, edgetrust-web/     submodules
```

## Known limitations

- Classification in the simulator is applied offline to the logged features. The live predictor in the RSU application still uses the earlier feature interface.
- The fog and SDN modules still depend on legacy trust state and are not evaluated.
- The VeReMi feature distributions (speed, received power, claimed distance) differ strongly from those at the simulated intersection. See Section V-D of the paper.

## Academic Citation

```bibtex
@unpublished{edgetrust_vanet_2026,
  author = {Mounik Sai, M. and Aashiq, E. and Vivek Vardhan, C. and Nishanth, K. and Abhinava Sai, J. and Neethu, M. R.},
  title  = {EdgeTrust-VANET: Leakage-Audited Roadside Misbehavior Detection with EMA Trust and Its Transfer Gap from VeReMi to Live Vehicular Simulation},
  note   = {Manuscript in preparation},
  year   = {2026}
}
```

## License

MIT, see `LICENSE`.

---

## Project Contributors and Research Team

EdgeTrust-VANET is developed by **Team 43** under the academic supervision of **Dr. Neethu M R** at **Amrita Vishwa Vidyapeetham, Amrita School of Computing, Coimbatore, India**.

All contributors across the core simulation engine and its nested submodules ([`edgetrust-ml`](https://github.com/edge-trust-vanet/edgetrust-ml) and [`edgetrust-web`](https://github.com/edge-trust-vanet/edgetrust-web)) are recognized below:

| Contributor | GitHub Profile | Primary Focus & Subsystem Ownership |
| :--- | :--- | :--- |
| **Edavalapati Aashiq** | [@Aashiq-Edavalapati](https://github.com/Aashiq-Edavalapati) | **Core Systems Architect:** OMNeT++ / Veins simulation engine, SDN adaptive forwarding controller, multi-district Fog consensus, visual Highway & Erlangen City deployments. |
| **Madisetty Mounik Sai** | [@mouniksai](https://github.com/mouniksai) | **Machine Learning Lead:** observable feature pipeline, model benchmark suite, data leakage audit, native C++ model exporter, and real-time Flask dashboard. |
| **Nishanth K** | [@NISHANTH-KONCHADA](https://github.com/NISHANTH-KONCHADA) | **Web Platform & Visualization Lead:** React 18 / Tailwind web portal, 60 FPS microscopic mobility canvas (`VanetCanvas.tsx`), LaTeX publication sources, and technical devlogs. |
| **Chitturi Vivek Vardhan** | [@thecodingvivek](https://github.com/thecodingvivek) | **Trust Engine & Sensitivity Optimization:** EMA trust sensitivity sweeps, model inference speed vs. memory trade-off profiling, and trust decay calibration. |
| **Juturu Naga Abhinava Sai** | [@abhinav-juturu](https://github.com/abhinav-juturu) | **Telemetry & Edge Profiling:** Vehicular network latency and jitter profiling, edge RSU memory footprint analysis, decentralized trust taxonomy, and systematic survey synthesis. |

> [!NOTE]
> Canonical contributor identities and legacy Git alias deduplication (e.g. mapping `NISHANTH-KONCHADA` and `nishanth k` to `Nishanth K`) are managed via [`.mailmap`](.mailmap). For detailed attribution, see [CONTRIBUTORS.md](CONTRIBUTORS.md).

### Project Supervision

- **Dr. Neethu M R**  
  *Project Supervisor & Assistant Professor*  
  Department of Computer Science and Engineering  
  Amrita School of Computing, Amrita Vishwa Vidyapeetham, Coimbatore, India  
  Email: `mr_neethu@cb.amrita.edu`
