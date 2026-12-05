"""One CLI for solving, benchmarking, inspecting encodings, and binary export."""

import argparse
import json
import sys
from pathlib import Path

from .backends import CADICAL, SAT_BACKENDS
from .cnf import ENCODINGS, encode
from .model import load_instance
from .solvers import solve, METHODS, OBJECTIVES
from .results import progress_output


def add_problem_options(parser):
    parser.add_argument(
        "--encoding", choices=ENCODINGS, default="staircase"
    )
    parser.add_argument("--objective", choices=OBJECTIVES, default="peak")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "benchmark":
        from scripts.experiment_matrix import main as run_matrix

        return run_matrix(argv[1:])

    parser = argparse.ArgumentParser(
        description="SALB3PM: binary objectives and selectable SAT oracles"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("solve")
    one.add_argument("instance")
    one.add_argument("--method", choices=METHODS, default="incremental_sat")
    one.add_argument("--sat-backend", choices=SAT_BACKENDS, default=CADICAL)
    one.add_argument("--time-limit", type=float, default=60)
    one.add_argument("--json-out")
    one.add_argument("--progress-out", help=argparse.SUPPRESS)
    add_problem_options(one)
    commands.add_parser("benchmark", help="Run the isolated 36-second matrix")
    stats = commands.add_parser("encoding-stats")
    stats.add_argument("instance")
    export = commands.add_parser("export")
    export.add_argument("instance")
    export.add_argument("output", help=".wcnf or .opb")
    export.add_argument("--formulation", choices=("shared", "paper"), default="shared")
    add_problem_options(export)
    args = parser.parse_args(argv)
    if args.command == "solve":
        if args.time_limit <= 0:
            parser.error("--time-limit must be positive")
        with progress_output(args.progress_out):
            result = solve(
                load_instance(args.instance),
                method=args.method,
                encoding=args.encoding,
                objective=args.objective,
                time_limit=args.time_limit,
                sat_backend=args.sat_backend,
            )
        text = json.dumps(result.as_dict(), ensure_ascii=False, indent=2)
        print(text)
        if args.json_out:
            out = Path(args.json_out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text + "\n", encoding="utf8")
        return 0 if result.status in ("OPTIMAL", "INFEASIBLE") else 1
    if args.command == "export":
        from .export import export_instance

        print(
            json.dumps(
                export_instance(
                    load_instance(args.instance),
                    args.output,
                    formulation=args.formulation,
                    encoding=args.encoding,
                    objective=args.objective,
                ),
                indent=2,
            )
        )
        return 0
    instance = load_instance(args.instance)
    for encoding in ("pairwise", "staircase"):
        formula = encode(instance, encoding).formula
        print(f"{encoding}: variables={formula.pool.top} clauses={len(formula.clauses)}")
    return 0
