"""Config overrides, result presentation, and statistics surviving hard timeout."""

import csv
import json
from pathlib import Path
import subprocess

import pytest

from salb3pm import cli
from scripts import experiment_matrix as matrix


def tiny_instance(tmp_path):
    path = tmp_path / "tiny.3pm"
    path.write_text("1 1 1\n1 2\n-1,-1\n")
    return path


def test_config_and_cli_overrides_dry_run(tmp_path, monkeypatch, capsys):
    tiny_instance(tmp_path)
    output = tmp_path / "results.csv"
    config = tmp_path / "matrix.json"
    config.write_text(
        json.dumps(
            {
                "datasets": [str(tmp_path)],
                "methods": ["maxsat"],
                "encodings": ["pairwise", "staircase"],
                "method_encodings": {"multiple_sat": ["pairwise", "binary"]},
                "time_limit": 36,
                "out": str(output),
            }
        )
    )

    def forbidden(*args):
        pytest.fail("dry run must not launch a solver")

    monkeypatch.setattr(matrix, "execute", forbidden)
    matrix.main(
        [
            "--config",
            str(config),
            "--methods",
            "multiple_sat",
            "incremental_sat",
            "--encodings",
            "staircase",
            "--repeat",
            "2",
            "--dry-run",
        ]
    )
    text = capsys.readouterr().out
    assert "4 runs; limit=36s" in text
    assert "multiple_sat, incremental_sat" in text
    assert "multiple_sat=staircase" in text
    assert not output.exists()


@pytest.mark.parametrize("source", ["config", "cli", "benchmark"])
def test_matrix_rejects_nonstandard_time_limit(tmp_path, capsys, source):
    args = [str(tiny_instance(tmp_path)), "--dry-run"]
    if source == "config":
        config = tmp_path / "matrix.json"
        config.write_text(json.dumps({"time_limit": 30}), encoding="utf8")
        args.extend(["--config", str(config)])
    else:
        args.extend(["--time-limit", "30"])
    with pytest.raises(SystemExit) as caught:
        if source == "benchmark":
            cli.main(["benchmark", *args])
        else:
            matrix.main(args)
    assert caught.value.code == 2
    assert "36-second time limit" in capsys.readouterr().err


def test_matrix_rejects_resume_into_old_budget(tmp_path, capsys):
    instance = tiny_instance(tmp_path)
    output = tmp_path / "older_results.csv"
    with output.open("w", encoding="utf8", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=matrix.FIELDS)
        writer.writeheader()
        writer.writerow({"status": "SAT", "time_limit_s": "30.0"})
    before = output.read_bytes()
    with pytest.raises(SystemExit) as caught:
        matrix.main([str(instance), "--out", str(output), "--resume"])
    assert caught.value.code == 2
    assert "non-36-second time limit" in capsys.readouterr().err
    assert output.read_bytes() == before


@pytest.mark.parametrize(
    "raw,display,optimal",
    [
        ("OPTIMAL", "SAT", True),
        ("INFEASIBLE", "UNSAT", False),
        ("TIMEOUT", "Timeout", False),
        ("UNAVAILABLE", "Error", False),
    ],
)
def test_output_columns_and_status(
    tmp_path, monkeypatch, capsys, raw, display, optimal
):
    instance = tiny_instance(tmp_path)
    monkeypatch.setattr(
        matrix,
        "execute",
        lambda *args: {
            "status": raw,
            "runtime_s": 1.25,
            "variables": 12,
            "clauses": 34,
        },
    )
    output = tmp_path / "output.csv"
    matrix.main(
        [
            str(instance),
            "--methods",
            "maxsat",
            "--encodings",
            "staircase",
            "--out",
            str(output),
        ]
    )
    text = capsys.readouterr().out
    assert all(
        label in text
        for label in ["Runtime(s)", "Variables", "Clauses", "Status", display]
    )
    with output.open(newline="") as fp:
        row = next(csv.DictReader(fp))
    assert row["status"] == display
    assert row["solver_status"] == raw
    assert row["optimality_proven"] == str(optimal)
    assert (row["runtime_s"], row["variables"], row["clauses"]) == ("1.25", "12", "34")


def test_hard_timeout_preserves_last_counts(monkeypatch):
    def killed(cmd, **kwargs):
        assert kwargs["timeout"] == 36
        progress = Path(cmd[cmd.index("--progress-out") + 1])
        progress.write_text(
            json.dumps(
                {
                    "status": "UNKNOWN",
                    "cnf_vars": 123,
                    "cnf_clauses": 999,
                    "cnf_peak_clauses": 456,
                    "metrics": {"power_peak": 10},
                }
            )
        )
        raise subprocess.TimeoutExpired(cmd, 36)

    monkeypatch.setattr(matrix, "run_command", killed)
    result = matrix.execute("unused.3pm", "maxsat", "staircase", "peak", 36)
    assert result["status"] == "TIMEOUT"
    assert not result["optimality_proven"]
    assert (result["variables"], result["clauses"], result["peak"]) == (123, 456, 10)


def test_timeout_before_encoding_has_unknown_counts(monkeypatch):
    def killed(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(matrix, "run_command", killed)
    result = matrix.execute("unused.3pm", "maxsat", "staircase", "peak", 36)
    assert result["variables"] is None and result["clauses"] is None
    assert result["status"] == "TIMEOUT"


def test_two_backend_matrix_resumes_only_missing_combinations(tmp_path, monkeypatch):
    instance = tiny_instance(tmp_path)
    output = tmp_path / "matrix.csv"
    config = matrix.ROOT / "configs/matrix_1993_2013.json"
    args = ["--config", str(config), str(instance), "--out", str(output)]
    calls = []

    def killed(cmd, **kwargs):
        method = cmd[cmd.index("--method") + 1]
        encoding = cmd[cmd.index("--encoding") + 1]
        backend = cmd[cmd.index("--sat-backend") + 1] if "--sat-backend" in cmd else None
        calls.append((method, encoding, backend))
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(matrix, "run_command", killed)
    sat_cases = {
        (method, encoding, backend)
        for method in ("maxsat", "multiple_sat", "incremental_sat")
        for encoding in ("staircase", "binary")
        for backend in ("cadical195", "glucose3")
    }
    original_encodings = ["--encodings", "staircase", "binary"]
    matrix.main(args + original_encodings + ["--sat-backends", "cadical195"])
    assert len(calls) == 8
    matrix.main(args + original_encodings)
    assert len(calls) == 14
    assert set(calls) == sat_cases | {
        ("gurobi", "staircase", None), ("cpsat", "staircase", None)
    }
    pairwise_cases = {
        (method, "pairwise", backend)
        for method in ("multiple_sat", "incremental_sat")
        for backend in ("cadical195", "glucose3")
    }
    matrix.main(args + ["--methods", "multiple_sat", "incremental_sat"])
    assert len(calls) == 18
    assert set(calls[14:]) == pairwise_cases
    matrix.main(args)
    assert len(calls) == 20
    assert set(calls[18:]) == {
        ("maxsat", "pairwise", "cadical195"),
        ("maxsat", "pairwise", "glucose3"),
    }
    matrix.main(args)
    assert len(calls) == 20
    with output.open(newline="") as fp:
        rows = list(csv.DictReader(fp))
    assert len(rows) == 20
    assert {row["encoding"] for row in rows if row["method"] in {"gurobi", "cpsat"}} == {
        "native"
    }
    assert {row["backend"] for row in rows if row["method"] == "maxsat"} == {
        "pysat:RC2/cadical195",
        "pysat:RC2/glucose3",
    }
