# Configurable 1993 and 2013 experiment matrix

Run from the repository root in Bash or Git Bash:

```bash
PYTHON=python bash scripts/run_matrix.sh
```

The defaults in [matrix_1993_2013.json](../configs/matrix_1993_2013.json) are:

| Setting | Default |
|---|---|
| Datasets | 130 files under `benchmarks/1993` and 100 under `benchmarks/2013` |
| SAT methods | Multiple SAT, Incremental SAT, RC2 MaxSAT |
| SAT/MaxSAT encodings | staircase, binary, pairwise |
| SAT backends | `cadical195`, `glucose3` |
| Native methods | Gurobi and CP-SAT, one run each per instance |
| Objective | peak |
| Time limit | 36 seconds per subprocess |
| Repetitions | 1 |
| Parallel runs | 4 |
| Runs | 230 × (3 × 3 × 2 + 2) = 4,600 |

Edit the JSON to choose datasets, methods, encodings, SAT backends,
repetitions, objective, output path and resume mode. `encodings` gives the default
list and `method_encodings` overrides it for individual methods. An explicit
`--encodings` applies the selected list to every selected non-native method.
Dataset entries may be directories, files or quoted glob patterns. Paths are
relative to the repository root when using the launcher. On Linux use
`PYTHON=python3`, or select a virtualenv interpreter explicitly. The time limit is
fixed at 36 seconds for matrix runs. An explicit `--time-limit 36` is accepted.

```bash
# Preview the full matrix without running or writing results.
PYTHON=python bash scripts/run_matrix.sh --dry-run

# Override selected fields without editing the JSON.
PYTHON=python bash scripts/run_matrix.sh \
  --datasets benchmarks/2013 \
  --methods multiple_sat incremental_sat maxsat \
  --encodings staircase --sat-backends cadical195 glucose3 \
  --out experiments/matrix_2013_staircase_36s.csv

# Load another configuration file.
PYTHON=python bash scripts/run_matrix.sh configs/my_matrix.json

# Equivalent Python command, also usable in PowerShell.
python -u scripts/experiment_matrix.py --config configs/matrix_1993_2013.json
python -m salb3pm benchmark --config configs/matrix_1993_2013.json
```

## Run independent jobs in parallel

The default preset sets `"workers": 4`. Change `workers` in the JSON or pass
`--workers` from the repository root. The command-line value takes precedence.

```powershell
python -m salb3pm benchmark --config configs/matrix_1993_2013.json --workers 4
```

Each run gets its own solver subprocess and 36-second wall-clock budget. The
runner writes and flushes completed runs as they finish, so parallel output can
have a different row order. On Ctrl+C, active solver processes can take up to
their remaining budget and cleanup time to exit. Resume picks up runs without a
saved row. Run only one matrix command per output CSV.

On a 16 GB machine, start with four workers and try eight if RAM usage leaves
room and throughput improves. CPU and memory contention can affect runtime and
timeout counts. Use the same worker count when comparing benchmark results and
record it alongside the machine configuration. Use one worker for timings in
isolation.

## Other presets

| Preset | Runs | Default CSV |
|---|---:|---|
| [1993 SAT/MaxSAT](../configs/matrix_1993.json) | 780 | `experiments/matrix_1993_sat_maxsat_36s.csv` |
| [1993 all solver families](../configs/matrix_all_1993.json) | 1,950 | `experiments/matrix_all_1993_36s.csv` |
| [Original 97-instance SAT matrix](SAT_PAPER97.md) | 582 per repetition | `experiments/sat_paper97_36s_r1.csv` |

The all-solver preset runs Multiple SAT, Incremental SAT, Binary SAT, paper cuts,
RC2 MaxSAT and RoundingSAT PB with pairwise and staircase. CPLEX, Gurobi and
CP-SAT each run once per instance. Its SAT and MaxSAT runs default to CaDiCaL195.

```bash
python -m pip install -r requirements.txt -r requirements-exact.txt
python scripts/install_roundingsat.py
PYTHON=python bash scripts/run_matrix_all.sh --dry-run
```

CPLEX and Gurobi need suitable licenses for larger models. RoundingSAT uses the
binary selected by `ROUNDINGSAT_BIN`, PATH or `tools/roundingsat`. The installer
records the download URL and SHA-256 in `SOURCE.json`.

## Output and comparison

The console prints these columns for every completed run:

```text
Instance          Method          Encoding  SAT backend  Run  Runtime(s)  Variables  Clauses  Constraints  Status
```

- **Runtime:** wall-clock seconds measured by the parent, including interpreter
  startup, input/encoding, and solving. Hard termination occurs at the configured
  budget without startup grace; process cleanup may add a small observed delay.
- **Variables:** highest allocated variable ID in the input CNF/objective circuit,
  or the number of variables in a native model.
- **Constraints:** input PB/MIP/CP constraints for native models (Clauses is N/A).
- **Clauses:** maximum simultaneously loaded input-clause count for a SAT solver,
  rather than all clauses emitted over Multiple's repeated rebuilds. Incremental
  includes its accumulated permanent bound clauses. MaxSAT includes hard and soft
  input clauses. Learned clauses and RC2's internal optimization counters are not
  included in these input-formula statistics.
- **Status:** SAT for completed optimal feasible runs, UNSAT for infeasible input
  instances, Timeout if the budget expires. The UNSAT bound proving an incumbent
  optimal does not make the original instance UNSAT. Environment/runtime failures
  remain Error, with their cause in `message`.

The CSV stores `runtime_s`, `variables`, `clauses`, `status`, plus raw
`solver_status`, `optimality_proven`, incumbent `peak`, backend and proof. This
preserves the distinction between a valid incumbent and a certified optimum.
Raw solve JSON still retains the legacy `cnf_clauses` counter and now additionally
provides `cnf_peak_clauses`; the matrix uses the latter.

The child publishes input-formula statistics during optimization. A killed run
retains the latest available counts and incumbent objective. If it times out
before encoding publishes statistics, Variables/Clauses display N/A and the CSV
cells are empty; these are not fabricated zero counts. Full incumbent schedules
are not recovered from a killed child.

The default matrix output is `experiments/matrix_1993_2013_36s.csv`. Each row is
flushed immediately. Re-running the same command with `resume=true` skips
recorded combinations, including recorded timeouts, using the SAT backend as
part of each SAT or MaxSAT run's identity. If a child exits before reporting its
backend, the runner records the requested SAT backend. Older SAT rows with an
empty backend need a new run to establish which backend was requested. The runner
requires a separate output file if an existing CSV uses another time limit or an
earlier schema. Use a new output file after changing solver code or data, or to
repeat a timed-out run. Use one writer per CSV.

For comparisons, record the repository commit, input provenance, machine, OS,
solver versions and license limits. Report certified optima, timeout rates and
runtime on common solved instances. When using PAR-2, charge 72 seconds per
timeout. Gurobi and CP-SAT run with one thread or worker. To compare feasibility
formulas before adding objective clauses, use `scripts/encoding_stats.py`.

`scripts/summarize_report_36s.py` reads the historical `matrix_1993_36s_2.csv`
and `matrix_2013_36s_2.csv`. The new 1993/2013 matrix has its own result file.
