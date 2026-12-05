# Power Peak Minimization for SALBP

Exact comparison of Multiple SAT, Incremental SAT, Binary SAT, paper cuts,
binary MaxSAT, native PB/RoundingSAT, CPLEX MIP, Gurobi MIP and OR-Tools CP-SAT on the same `.3pm` instances.
SAT and RC2 MaxSAT support **PySAT CaDiCaL195** (the default) and **Glucose3**.

## Install and run

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-enhanced.txt
python -m salb3pm solve examples/small_example.3pm --method incremental_sat
python -m salb3pm solve examples/small_example.3pm --method multiple_sat
python -m salb3pm solve examples/small_example.3pm --method maxsat
python -m salb3pm solve examples/small_example.3pm --method maxsat --encoding binary --sat-backend glucose3
python -m pytest
```

Gurobi needs `gurobipy` and a working license. Gurobi and CP-SAT use their
native engines.

## Source layout

```text
salb3pm/
  cli.py               solve / benchmark / encoding-stats / export
  model.py             instance parser and independent schedule validator
  cnf.py               staircase/binary/pairwise feasibility and binary PB objective
  backends.py          PySAT oracle lifecycle and deadline polling
  results.py           objective names and shared result schema
  paper.py             original MSAT-E binary formulation and reduction rules
  export.py            binary WCNF / OPB writers
  solvers/
    __init__.py        public solve() dispatcher
    sat.py             Multiple, Incremental, binary search and paper cuts
    maxsat.py          binary weighted RC2 with a selectable SAT oracle
    mip.py             shared time-indexed MIP formulation
    gurobi.py          Gurobi adapter
    cplex.py           CPLEX adapter
    pb.py              native OPB / RoundingSAT adapter
    cpsat.py           direct .3pm CP-SAT model
solvers/               CLI shortcuts and external .lp adapters, grouped by family
scripts/               isolated benchmark runner and encoding statistics
tests/                 correctness, solver lifecycle, CLI and export checks
benchmarks/            original benchmark inputs
```

`from salb3pm.solvers import solve` remains the public Python API. The old
monolithic `salb3pm/solvers.py` is replaced by the package above. MapleSAT,
inaugural/unary I variants, duplicate E/I SAT implementations, the DPLL fallback
and the selectable `--solver` option have been removed. Use the four named SAT
shortcuts in `solvers/SAT_based/` instead of the old `Cadical-*` scripts.

## Methods and encodings

- `multiple_sat`: rebuild the full CNF and create a fresh solver at each strictly smaller bound.
- `incremental_sat`: build one CNF/objective circuit and permanently append tighter-bound clauses.
- `binary_sat`: binary search, with a fresh solver for each midpoint decision.
- `paper_cuts`: repeatedly forbid overload task sets on one persistent solver.
- `maxsat`: minimize weighted binary objective bits with RC2.
- `pb`: native weighted OPB optimization with RoundingSAT.
- `gurobi`, `cplex`, `cpsat`: native mathematical models, reported with `encoding=native`.

`--encoding staircase|binary|pairwise` selects how to represent station and
start-time decisions. Staircase uses ordered thresholds, binary uses bit vectors
and derives the thresholds from them, and pairwise uses one variable per value.
All three use binary objective bits with Binary Merger PB constraints.

The default objective is `peak`. `total_energy` is schedule invariant, so its
optimization reduces to feasibility. `station_peak_sum` is a separate capacity
objective, not consumed energy. See [the formulation](docs/FORMULATION.md).

## Binary export

```powershell
python -m salb3pm export examples/small_example.3pm output/shared.wcnf
python -m salb3pm export examples/small_example.3pm output/paper.wcnf --formulation paper
python -m salb3pm export examples/small_example.3pm output/paper.opb --formulation paper
```

`shared` uses the selected feasibility encoding. `paper` retains the
original MSAT-E feasibility constraints and reduction rules, with Binary Merger,
`max(w_i)` as lower bound and the minimum binary bit count. OPB translates the
same hard CNF clauses and binary bit costs; it is not a separate native-PB model.
`MSAT-E.py` and `PBO-E.py` are export-only shortcuts taking input and output paths.
Use `RC2-SALB3PM.py` or `--method maxsat` to solve the shared binary model.

## Reproducible experiments

The default launcher uses [matrix_1993_2013.json](configs/matrix_1993_2013.json).
MaxSAT, Multiple SAT and Incremental SAT each use `staircase`, `binary` and
`pairwise` on both SAT backends. Gurobi and CP-SAT each run once per instance.
The 230 instances and 20 configurations yield **4,600 runs** with a fixed
36-second limit per run. The runner writes to `experiments/matrix_1993_2013_36s.csv`.
See [RUN_MATRIX.md](docs/RUN_MATRIX.md) for the other presets and output fields.

```powershell
python scripts/experiment_matrix.py --config configs/matrix_1993_2013.json --dry-run
python -m salb3pm benchmark --config configs/matrix_1993_2013.json
```

Console/CSV output includes Runtime, Variables, Clauses and SAT/UNSAT/Timeout,
with the raw optimization status and proof retained separately in CSV.

For the focused three-SAT matrix on a separately supplied original 97-instance
dataset, see [SAT_PAPER97.md](docs/SAT_PAPER97.md):

```bash
bash scripts/run_sat_paper97.sh /path/to/original_97_instances 36 1
```

```powershell
python scripts/experiment_matrix.py "examples/*.3pm" --out experiments/examples_36s.csv
python scripts/encoding_stats.py "examples/*.3pm" --out experiments/current_sizes.csv
```

The matrix runner enforces the subprocess limit and records runtime, status and
proof. Single-instance `solve` commands accept their own time limit.
The report script reads its original 36-second CSVs as a separate data source.
