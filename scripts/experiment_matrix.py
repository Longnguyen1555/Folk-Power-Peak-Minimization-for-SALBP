#!/usr/bin/env python3
"""Isolated process benchmark with a 36-second wall-clock cutoff per run.

Unlike running RC2 in-process, subprocess timeout can stop any backend.
Every status and metric comes from the JSON-returning validated solver.
"""

import argparse
import csv
import glob
import hashlib
import json
import subprocess
import sys
import time
import tempfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from itertools import islice
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from salb3pm.backends import CADICAL, SAT_BACKENDS
from salb3pm.cnf import ENCODINGS
from salb3pm.processes import run_command
from salb3pm.results import METHODS, OBJECTIVES, normalized_objective

SAT_METHODS = {"multiple_sat", "incremental_sat", "binary_sat", "paper_cuts", "maxsat"}
NATIVE_METHODS = {"gurobi", "cplex", "cpsat"}
FIELDS = [
    "instance",
    "instance_file",
    "method",
    "encoding",
    "objective",
    "repeat",
    "time_limit_s",
    "status",
    "solver_status",
    "optimality_proven",
    "runtime_s",
    "wall_time_s",
    "solve_time_s",
    "peak",
    "total_energy",
    "station_peak_sum",
    "variables",
    "clauses",
    "constraints",
    "iterations",
    "solver_instances",
    "backend",
    "proof",
    "message",
]
KEY_FIELDS = (
    "instance_file",
    "method",
    "encoding",
    "objective",
    "repeat",
    "time_limit_s",
)
DEFAULT_METHODS = ["multiple_sat", "incremental_sat", "maxsat"]
MATRIX_TIME_LIMIT_S = 36.0


def display_status(status):
    return {
        "OPTIMAL": "SAT",
        "SAT": "SAT",
        "INFEASIBLE": "UNSAT",
        "UNSAT": "UNSAT",
        "TIMEOUT": "Timeout",
        "Timeout": "Timeout",
    }.get(status, "Error")


def metrics_from_result(data, wall, status=None, message=None):
    metrics = data.get("metrics") or {}
    raw_status = status or data.get("status", "UNKNOWN")
    clauses = data.get("cnf_peak_clauses")
    return {
        "status": raw_status,
        "solver_status": raw_status,
        "optimality_proven": raw_status == "OPTIMAL",
        "runtime_s": wall,
        "wall_time_s": wall,
        "solve_time_s": data.get("elapsed_s"),
        "peak": metrics.get("power_peak"),
        "total_energy": metrics.get("total_energy"),
        "station_peak_sum": metrics.get("station_peak_sum"),
        "variables": (
            data.get("cnf_vars")
            if data.get("cnf_vars") is not None
            else data.get("model_variables")
        ),
        "clauses": clauses if clauses is not None else data.get("cnf_clauses"),
        "constraints": data.get("model_constraints"),
        "iterations": data.get("iterations"),
        "solver_instances": data.get("solver_instances"),
        "backend": data.get("backend"),
        "proof": data.get("proof"),
        "message": message if message is not None else data.get("message", ""),
    }


def row_key(row):
    key = tuple(str(row[field]) for field in KEY_FIELDS)
    if row["method"] in SAT_METHODS:
        backend = row["backend"].rsplit(":", 1)[-1].rsplit("/", 1)[-1]
        return (*key, backend)
    return key


def manifest_paths(filename):
    manifest = json.loads(Path(filename).read_text(encoding="utf8"))
    paths = []
    for record in manifest["instances"]:
        path = Path(record["path"]).resolve()
        if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError(f"Instance changed since manifest creation: {path}")
        paths.append(str(path))
    if not paths or len(paths) != len(set(paths)):
        raise ValueError("Manifest must contain unique, nonempty instance paths")
    return paths


def execute(path, method, encoding, objective, cutoff, sat_backend=None):
    cmd = [
        sys.executable,
        "-m",
        "salb3pm",
        "solve",
        str(path),
        "--method",
        method,
        "--encoding",
        encoding,
        "--objective",
        objective,
        "--time-limit",
        str(cutoff),
    ]
    if sat_backend is not None:
        cmd.extend(["--sat-backend", sat_backend])
    with tempfile.TemporaryDirectory(prefix="salb3pm-") as directory:
        progress = Path(directory) / "progress.json"
        cmd.extend(["--progress-out", str(progress)])
        started = time.monotonic()
        try:
            result = run_command(cmd, cwd=ROOT, timeout=cutoff)
        except subprocess.TimeoutExpired:
            try:
                data = json.loads(progress.read_text(encoding="utf8"))
            except (OSError, ValueError):
                data = {}
            return metrics_from_result(
                data,
                round(time.monotonic() - started, 6),
                "TIMEOUT",
                "Hard subprocess cutoff; last published input-formula statistics",
            )
        wall = round(time.monotonic() - started, 6)
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError:
            return metrics_from_result(
                {}, wall, "ERROR", (result.stderr or result.stdout)[-500:]
            )
        return metrics_from_result(data, wall)


def execute_row(row, sat_backend):
    backend = row["backend"]
    encoding = row["encoding"]
    row.update(
        execute(
            row["instance_file"],
            row["method"],
            "staircase" if encoding == "native" else encoding,
            row["objective"],
            row["time_limit_s"],
            sat_backend,
        )
    )
    # A cutoff can happen before the child publishes its backend.
    row["backend"] = row["backend"] or backend
    raw_status = row.get("solver_status", row["status"])
    row["solver_status"] = raw_status
    row["optimality_proven"] = raw_status == "OPTIMAL"
    row["runtime_s"] = row.get("runtime_s", row.get("wall_time_s"))
    row["status"] = display_status(raw_status)
    return row, sat_backend


def completed_rows(rows, workers):
    if workers == 1:
        for row, sat_backend in rows:
            yield execute_row(row, sat_backend)
        return

    # The threads supervise child solver processes. Keep only one job per slot
    # in flight so an interruption does not leave a queue of solver launches.
    with ThreadPoolExecutor(max_workers=workers) as executor:
        pending = {executor.submit(execute_row, *job) for job in islice(rows, workers)}
        while pending:
            # Poll so Ctrl+C is responsive while waiting on Windows.
            done, pending = wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
            for future in done:
                yield future.result()
                for job in islice(rows, 1):
                    pending.add(executor.submit(execute_row, *job))


def main(argv=None):
    preliminary = argparse.ArgumentParser(add_help=False)
    preliminary.add_argument("--config")
    selected, _ = preliminary.parse_known_args(argv)
    settings = {}
    if selected.config:
        try:
            settings = json.loads(Path(selected.config).read_text(encoding="utf8"))
            allowed = {
                "datasets",
                "methods",
                "encodings",
                "method_encodings",
                "sat_backends",
                "objective",
                "time_limit",
                "repeat",
                "workers",
                "out",
                "resume",
            }
            if not isinstance(settings, dict) or set(settings) - allowed:
                raise ValueError(
                    "Unknown configuration keys; use " + ", ".join(sorted(allowed))
                )
            for key in ("datasets", "methods", "encodings", "sat_backends"):
                if key in settings and (
                    not isinstance(settings[key], list)
                    or not settings[key]
                    or any(not isinstance(item, str) for item in settings[key])
                ):
                    raise ValueError(f"{key} must be a nonempty list of strings")
        except (OSError, ValueError) as exc:
            preliminary.error(str(exc))
    ap = argparse.ArgumentParser(
        description="Reproducible per-process exact SALB3PM benchmark"
    )
    ap.add_argument(
        "--config", help="JSON matrix configuration; CLI options override its values"
    )
    ap.add_argument(
        "--datasets",
        nargs="+",
        help="Dataset directories, instance files or quoted globs",
    )
    ap.add_argument(
        "instances",
        nargs="*",
        help="Paths or quoted globs, e.g. 'benchmarks/1993/MERTENS-*.3pm'",
    )
    ap.add_argument(
        "--manifest", help="JSON instance manifest with path and SHA-256 per file"
    )
    ap.add_argument(
        "--methods",
        nargs="+",
        choices=METHODS,
        default=settings.get("methods", DEFAULT_METHODS),
    )
    ap.add_argument(
        "--encodings",
        nargs="+",
        choices=ENCODINGS,
        help="Override the configured encodings for every selected non-native method",
    )
    ap.add_argument(
        "--sat-backends",
        nargs="+",
        choices=SAT_BACKENDS,
        default=settings.get("sat_backends", [CADICAL]),
        help="PySAT oracles for SAT and RC2 MaxSAT runs",
    )
    ap.add_argument(
        "--objective", choices=OBJECTIVES, default=settings.get("objective", "peak")
    )
    ap.add_argument(
        "--time-limit",
        type=float,
        default=settings.get("time_limit", MATRIX_TIME_LIMIT_S),
        help="Fixed at 36 seconds per run",
    )
    ap.add_argument("--repeat", type=int, default=settings.get("repeat", 1))
    ap.add_argument(
        "--workers",
        type=int,
        default=settings.get("workers", 1),
        help="Maximum solver runs at once (default: 1)",
    )
    ap.add_argument("--out", default=settings.get("out", "experiments/results_36s.csv"))
    ap.add_argument(
        "--resume",
        action=argparse.BooleanOptionalAction,
        default=settings.get("resume", False),
        help="Append missing runs without overwriting existing rows",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the matrix without launching solvers or writing results",
    )
    args = ap.parse_args(argv)
    try:
        args.time_limit = float(args.time_limit)
    except (TypeError, ValueError):
        ap.error("Matrix runs require a 36-second time limit")
    if args.time_limit != MATRIX_TIME_LIMIT_S:
        ap.error("Matrix runs require a 36-second time limit")
    if type(args.repeat) is not int or args.repeat <= 0:
        ap.error("--repeat must be a positive integer")
    if type(args.workers) is not int or args.workers <= 0:
        ap.error("--workers must be a positive integer")
    if not isinstance(args.resume, bool):
        ap.error("resume must be true or false")
    if args.objective not in OBJECTIVES:
        ap.error("Invalid objective in configuration")
    default_encodings = args.encodings or settings.get("encodings", ["pairwise", "staircase"])
    if any(method not in METHODS for method in args.methods) or any(
        enc not in ENCODINGS for enc in default_encodings
    ):
        ap.error("Invalid method or encoding in configuration")
    method_encodings = settings.get("method_encodings", {})
    if not isinstance(method_encodings, dict):
        ap.error("method_encodings must map method names to lists of encodings")
    for method, encodings in method_encodings.items():
        if method not in METHODS or method in NATIVE_METHODS:
            ap.error(f"method_encodings does not support method {method!r}")
        if (
            not isinstance(encodings, list)
            or not encodings
            or any(encoding not in ENCODINGS for encoding in encodings)
        ):
            ap.error(f"method_encodings for {method!r} must list valid encodings")
    if any(backend not in SAT_BACKENDS for backend in args.sat_backends):
        ap.error("Invalid SAT backend in configuration")
    if args.instances and args.datasets:
        ap.error("Use positional instances OR --datasets")
    inputs = (
        args.instances
        or args.datasets
        or ([] if args.manifest else settings.get("datasets", []))
    )
    if bool(inputs) == bool(args.manifest):
        ap.error("Provide instance paths/globs OR --manifest")
    try:
        paths = (
            manifest_paths(args.manifest)
            if args.manifest
            else sorted(
                {
                    str(Path(x).resolve())
                    for g in inputs
                    for x in (
                        [str(p) for p in Path(g).rglob("*.3pm")]
                        if Path(g).is_dir()
                        else (glob.glob(g) or [g])
                    )
                }
            )
        )
        for path in paths:
            if not Path(path).is_file():
                raise ValueError(f"Instance does not exist: {path}")
        if not paths:
            raise ValueError("No .3pm instances found in the selected datasets")
    except (ValueError, KeyError, OSError) as exc:
        ap.error(str(exc))
    encodings_by_method = {
        method: ["native"]
        if method in NATIVE_METHODS
        else args.encodings or method_encodings.get(method, default_encodings)
        for method in args.methods
    }
    configurations = dict.fromkeys(
        (method, encoding, sat_backend)
        for method, encodings in encodings_by_method.items()
        for encoding in encodings
        for sat_backend in (args.sat_backends if method in SAT_METHODS else [None])
    )
    planned = len(configurations) * len(paths) * args.repeat
    print(
        f"Matrix: {len(paths)} instances x {len(args.methods)} methods; "
        f"{planned} runs; limit={args.time_limit:g}s; workers={args.workers}",
        flush=True,
    )
    print(
        f"Methods: {', '.join(args.methods)}; "
        f"SAT backends: {', '.join(args.sat_backends)}; objective: {args.objective}",
        flush=True,
    )
    encoding_summary = "; ".join(
        f"{method}={', '.join(encodings)}" for method, encodings in encodings_by_method.items()
    )
    print(f"Encodings by method: {encoding_summary}", flush=True)
    if args.dry_run:
        print(f"Output: {args.out}; resume={args.resume}; no solvers launched")
        return
    out = Path(args.out)
    completed = set()
    append = args.resume and out.exists() and out.stat().st_size > 0
    if append:
        with out.open(encoding="utf8", newline="") as fp:
            reader = csv.DictReader(fp)
            if reader.fieldnames != FIELDS:
                ap.error("Existing CSV schema differs; choose a new output file")
            for row in reader:
                if (
                    None in row
                    or any(value is None for value in row.values())
                    or not row["status"]
                ):
                    ap.error(
                        "Existing CSV contains an incomplete row; repair it before resuming"
                    )
                try:
                    time_limit = float(row["time_limit_s"])
                except ValueError:
                    ap.error("Existing CSV has an invalid time limit; choose a new output file")
                if time_limit != MATRIX_TIME_LIMIT_S:
                    ap.error("Existing CSV has a non-36-second time limit; choose a new output file")
                row["time_limit_s"] = time_limit
                completed.add(row_key(row))
    elif out.exists() and out.stat().st_size > 0:
        ap.error("Output exists; use --resume or a new --out path")
    print(
        f"{'Instance':25} {'Method':16} {'Encoding':10} {'SAT backend':11} {'Run':>3} {'Runtime(s)':>11} {'Variables':>10} {'Clauses':>10} {'Constraints':>11} {'Status':>8}",
        flush=True,
    )
    out.parent.mkdir(parents=True, exist_ok=True)

    def pending_rows():
        constant_objective = normalized_objective(args.objective) == "total_energy"
        for path in paths:
            for method, enc, sat_backend in configurations:
                backend = ""
                if sat_backend:
                    uses_rc2 = method == "maxsat" and not constant_objective
                    backend = f"pysat:RC2/{sat_backend}" if uses_rc2 else f"pysat:{sat_backend}"
                for rep in range(1, args.repeat + 1):
                    row = {
                        "instance": Path(path).name,
                        "instance_file": path,
                        "method": method,
                        "encoding": enc,
                        "objective": args.objective,
                        "repeat": rep,
                        "time_limit_s": args.time_limit,
                        "backend": backend,
                    }
                    if row_key(row) not in completed:
                        yield row, sat_backend

    written = 0
    with (
        out.open("a" if append else "w", encoding="utf8", newline="") as fp,
        closing(completed_rows(pending_rows(), min(args.workers, planned))) as results,
    ):
        writer = csv.DictWriter(fp, fieldnames=FIELDS)
        if not append:
            writer.writeheader()
            fp.flush()
        for row, sat_backend in results:
            writer.writerow(row)
            fp.flush()
            written += 1
            runtime = f"{row['runtime_s']:.3f}" if row["runtime_s"] is not None else "N/A"
            variables = row.get("variables")
            clauses = row.get("clauses")
            constraints = row.get("constraints")
            print(
                f"{row['instance']:25} {row['method']:16} {row['encoding']:10} {sat_backend or '-':11} "
                f"{row['repeat']:>3} {runtime:>11} {str(variables) if variables is not None else 'N/A':>10} "
                f"{str(clauses) if clauses is not None else 'N/A':>10} "
                f"{str(constraints) if constraints is not None else 'N/A':>11} {row['status']:>8}",
                flush=True,
            )
    print(f"Wrote {written} rows; skipped {planned - written} existing runs: {out}")


if __name__ == "__main__":
    main()
