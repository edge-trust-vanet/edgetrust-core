#!/usr/bin/env bash
# Runs the Eval_* configurations of fourway.ini (5 repetitions each) and copies the
# raw outputs to results/raw/simulation/<config>/seed_<r>/.
# Requires OMNeT++ 6.x (setenv sourced), Veins 5.2 with the EdgeTrust modules built
# (see README "Reproducing the paper"), and SUMO on PATH.
set -euo pipefail
VEINS_DIR=${VEINS_DIR:?set VEINS_DIR to the Veins checkout}
SIM_DIR="$VEINS_DIR/examples/edgetrust"
CORE_DIR="$(cd "$(dirname "$0")/.." && pwd)"
CONFIGS=${CONFIGS:-"Eval_Sparse Eval_Medium Eval_Dense Eval_RushHour"}
RUNS=${RUNS:-"0..4"}            # OMNeT++ repetition range
OUT_ROOT=${OUT_ROOT:-"$CORE_DIR/results/raw/simulation"}
REPS=$(seq ${RUNS%..*} ${RUNS#*..})
port=9990
pids=()
for cfg in $CONFIGS; do
  port=$((port + 1))
  "$VEINS_DIR/bin/veins_launchd" -p "$port" -c "$(command -v sumo)" > "$SIM_DIR/launchd_$cfg.log" 2>&1 &
  launchd=$!
  (
    cd "$SIM_DIR"
    ./run -u Cmdenv -f fourway.ini -c "$cfg" -r "$RUNS" --result-dir="results/$cfg" \
      --"*.manager.port=$port" > "results_$cfg.log" 2>&1
    kill "$launchd" 2>/dev/null || true
    for r in $REPS; do
      out="$OUT_ROOT/$cfg/seed_$r"
      mkdir -p "$out"
      gzip -n -c "results/$cfg/rsu_messages_${cfg}_r$r.csv" > "$out/rsu_messages.csv.gz"
      gzip -n -c "results/$cfg/$cfg-#$r.sca" > "$out/scalars.sca.gz"
    done
  ) &
  pids+=($!)
  sleep 2
done
for p in "${pids[@]}"; do wait "$p"; done
echo "campaign finished"
