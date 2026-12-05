#!/usr/bin/env python3
"""Rebuild the report's 36-second tables and plots without running solvers.

Only the two explicitly listed ``_2`` CSVs are inputs. Never merge time budgets.
Run from the repository root; generated files live under docs/report_36s/.
Install cnsplots and its plotting dependencies in the selected Python environment.
An optional workspace-local tmp/report_deps is also supported.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tmp/report_deps"))
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "tmp/report_mpl"))
from salb3pm.model import load_instance

SOURCES = {
    "1993": ["matrix_1993_36s_2.csv"],
    "2013": ["matrix_2013_36s_2.csv"],
}
METHODS = ["multiple_sat", "incremental_sat", "maxsat"]
ENCODINGS = ["pairwise", "staircase"]
CONFIGS = [(m, e) for m in METHODS for e in ENCODINGS]
LABELS = {"multiple_sat": "Multiple", "incremental_sat": "Incremental", "maxsat": "MaxSAT"}
OUT = ROOT / "docs/report_36s"
LIMIT = 36.0


def mean(values):
    values = list(values)
    return st.mean(values) if values else None


def fmt(x, digits=2):
    return "--" if x is None else f"{x:,.{digits}f}".replace(",", r"\,")


def esc(s):
    return str(s).replace("_", r"\_").replace("%", r"\%")


def write_csv(name, rows):
    if not rows:
        return
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_tex(name, lines):
    (OUT / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows, source_info, instances = [], [], {}
    for dataset, files in SOURCES.items():
        expected = {p.name for p in (ROOT / "benchmarks" / dataset).glob("*.3pm")}
        for cohort, filename in enumerate(files, 1):
            path = ROOT / "experiments" / filename
            raw = list(csv.DictReader(path.open(encoding="utf-8-sig", newline="")))
            keys = set()
            for r in raw:
                instance = r["instance"].replace("\\", "/").rsplit("/", 1)[-1]
                key = (instance, r["method"], r["encoding"])
                assert key not in keys, (filename, key)
                keys.add(key)
                assert r["objective"] == "peak" and float(r["time_limit_s"]) == LIMIT
                assert r["repeat"] == "1"  # source file identifies the second cohort
                assert (r["method"], r["encoding"]) in CONFIGS
                assert r["solver_status"] in {"OPTIMAL", "TIMEOUT"}
                optimal = r["solver_status"] == "OPTIMAL"
                assert (r["optimality_proven"] == "True") == optimal
                assert r["status"] == ("SAT" if optimal else "Timeout")
                assert not optimal or (r["peak"] and r["proof"] and float(r["runtime_s"]) <= LIMIT)
                ikey = (dataset, instance)
                if ikey not in instances:
                    instances[ikey] = load_instance(ROOT / "benchmarks" / dataset / instance)
                ins = instances[ikey]
                peak = int(r["peak"]) if r["peak"] else None
                assert peak is None or ins.peak_lower_bound <= peak <= ins.peak_upper_bound
                if r["total_energy"]:
                    assert int(r["total_energy"]) == ins.total_energy
                runtime = float(r["wall_time_s"])
                assert runtime == float(r["runtime_s"]) and runtime >= 0
                rows.append(dict(
                    dataset=dataset, cohort=cohort, source=filename, instance=instance,
                    method=r["method"], encoding=r["encoding"], optimal=optimal,
                    runtime=runtime, peak=peak,
                    variables=int(r["variables"]) if r["variables"] else None,
                    clauses=int(r["clauses"]) if r["clauses"] else None,
                    iterations=int(r["iterations"]) if r["iterations"] else None,
                    par2=runtime if optimal else 2 * LIMIT,
                    backend=r["backend"], proof=r["proof"],
                ))
            assert keys == {(i, m, e) for i in expected for m, e in CONFIGS}
            source_info.append(dict(dataset=dataset, cohort=cohort, file=filename,
                rows=len(raw), instances=len(expected), optimal=sum(r["solver_status"] == "OPTIMAL" for r in raw),
                timeout=sum(r["solver_status"] == "TIMEOUT" for r in raw),
                sha256=hashlib.sha256(path.read_bytes()).hexdigest()))

    by_inst, by_config, by_key = defaultdict(list), defaultdict(list), {}
    for r in rows:
        by_inst[r["dataset"], r["instance"]].append(r)
        by_config[r["dataset"], r["method"], r["encoding"]].append(r)
        by_key[r["dataset"], r["cohort"], r["instance"], r["method"], r["encoding"]] = r
    for ikey, group in by_inst.items():
        known = {r["peak"] for r in group if r["optimal"]}
        assert len(known) <= 1, (ikey, known)
        assert not known or all(r["peak"] is None or r["peak"] >= next(iter(known)) for r in group)

    per_instance = []
    for (dataset, instance), group in sorted(by_inst.items()):
        ins = instances[dataset, instance]
        optimum = next((r["peak"] for r in group if r["optimal"]), None)
        for m, e in CONFIGS:
            rr = [r for r in group if r["method"] == m and r["encoding"] == e]
            repeats = len(SOURCES[dataset])
            assert len(rr) == repeats
            per_instance.append(dict(dataset=dataset, instance=instance, n=ins.n,
                stations=ins.stations, cycle=ins.cycle, method=m, encoding=e,
                optimal_runs=sum(r["optimal"] for r in rr), repeats=repeats,
                mean_wall_s=mean(r["runtime"] for r in rr), mean_par2_s=mean(r["par2"] for r in rr),
                final_peak_runs=sum(r["peak"] is not None for r in rr),
                mean_final_peak=mean(r["peak"] for r in rr if r["peak"] is not None),
                certified_optimum=optimum, mean_variables=mean(r["variables"] for r in rr if r["variables"] is not None),
                mean_clauses=mean(r["clauses"] for r in rr if r["clauses"] is not None)))
    summary = []
    for (d, m, e), rr in by_config.items():
        pp = [p for p in per_instance if (p["dataset"], p["method"], p["encoding"]) == (d, m, e)]
        summary.append(dict(dataset=d, method=m, encoding=e, instances=len(pp), runs=len(rr),
            optimal_runs=sum(r["optimal"] for r in rr),
            mean_optimal_instances=sum(r["optimal"] for r in rr) / len(SOURCES[d]),
            optimal_percent=100 * mean(r["optimal"] for r in rr),
            timeout_percent=100 * mean(not r["optimal"] for r in rr),
            both_optimal=sum(p["optimal_runs"] == len(SOURCES[d]) for p in pp),
            any_optimal=sum(p["optimal_runs"] >= 1 for p in pp),
            mean_wall_s=mean(r["runtime"] for r in rr), mean_par2_s=mean(r["par2"] for r in rr),
            mean_optimal_wall_s=mean(r["runtime"] for r in rr if r["optimal"]),
            final_peak_percent=100 * mean(r["peak"] is not None for r in rr),
            stats_runs=sum(r["variables"] is not None and r["clauses"] is not None for r in rr),
            mean_variables=mean(r["variables"] for r in rr if r["variables"] is not None),
            mean_clauses=mean(r["clauses"] for r in rr if r["clauses"] is not None)))
    summary.sort(key=lambda s: (s["dataset"], CONFIGS.index((s["method"], s["encoding"]))))

    paired = []
    for d in SOURCES:
        for e in ENCODINGS:
            for a, b in [(METHODS[0], METHODS[1]), (METHODS[0], METHODS[2]), (METHODS[1], METHODS[2])]:
                matched = []
                for (dd, inst), rr in by_inst.items():
                    if dd != d:
                        continue
                    ra = [r for r in rr if r["encoding"] == e and r["method"] == a]
                    rb = [r for r in rr if r["encoding"] == e and r["method"] == b]
                    if all(r["optimal"] for r in ra + rb):
                        matched.append((mean(r["runtime"] for r in ra), mean(r["runtime"] for r in rb)))
                ma, mb = mean(p[0] for p in matched), mean(p[1] for p in matched)
                paired.append(dict(dataset=d, encoding=e, method_a=a, method_b=b,
                    common_instances=len(matched), mean_a_s=ma, mean_b_s=mb,
                    ratio_a_over_b=ma / mb if ma is not None else None,
                    wins_a=sum(a < b for a, b in matched), wins_b=sum(b < a for a, b in matched)))

    encoding_pairs = []
    size_pairs = []
    for d in SOURCES:
        for m in METHODS:
            times, sizes = [], []
            for (dd, inst), rr in by_inst.items():
                if dd != d:
                    continue
                p = [r for r in rr if r["method"] == m and r["encoding"] == "pairwise"]
                s = [r for r in rr if r["method"] == m and r["encoding"] == "staircase"]
                if all(r["optimal"] for r in p+s):
                    times.append((mean(r["runtime"] for r in p), mean(r["runtime"] for r in s)))
                if all(r["variables"] is not None and r["clauses"] is not None for r in p+s):
                    sizes.append(tuple(mean(r[k] for r in a) for a, k in
                        [(p, "variables"), (s, "variables"), (p, "clauses"), (s, "clauses")]))
            mtp, mts = mean(x[0] for x in times), mean(x[1] for x in times)
            encoding_pairs.append(dict(dataset=d, method=m, common_instances=len(times),
                mean_pairwise_s=mtp, mean_staircase_s=mts,
                ratio_pairwise_over_staircase=mtp/mts if mtp is not None else None))
            av = [mean(x[k] for x in sizes) for k in range(4)]
            size_pairs.append(dict(dataset=d, method=m, common_instances=len(sizes),
                variables_pairwise=av[0], variables_staircase=av[1],
                clauses_pairwise=av[2], clauses_staircase=av[3],
                clause_reduction_percent=100*(1-av[3]/av[2]) if sizes else None))

    anomalies = [{k: r[k] for k in ["dataset", "source", "instance", "method", "encoding", "runtime", "peak"]}
                 for r in rows if r["runtime"] > 2 * LIMIT]
    metadata = {}
    for d in SOURCES:
        ii = [v for (dd, _), v in instances.items() if dd == d]
        rr = [r for r in rows if r["dataset"] == d]
        metadata[d] = dict(instances=len(ii), runs=len(rr), optimal=sum(r["optimal"] for r in rr),
            timeout=sum(not r["optimal"] for r in rr),
            union_certified=sum(any(r["optimal"] for r in group) for (dd, _), group in by_inst.items() if dd == d),
            n_min=min(i.n for i in ii), n_max=max(i.n for i in ii),
            m_min=min(i.stations for i in ii), m_max=max(i.stations for i in ii),
            c_min=min(i.cycle for i in ii), c_max=max(i.cycle for i in ii))
    manifest = dict(as_of="2026-11-30", limit_s=LIMIT,
        repeats_from_files={d: len(files) for d, files in SOURCES.items()},
        source_files=source_info, datasets=metadata, total_runs=len(rows),
        total_optimal=sum(r["optimal"] for r in rows), anomalies=anomalies,
        provenance_note="Run commit and historical machine metadata are not recorded in the CSVs.",
        source_snapshot_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted((ROOT / "benchmarks").rglob("*.3pm")) if p.parent.name in SOURCES})
    (OUT / "analysis.json").write_text(json.dumps(dict(manifest=manifest, summary=summary, paired=paired,
        encoding_pairs=encoding_pairs, size_pairs=size_pairs),
        indent=2, ensure_ascii=False), encoding="utf-8")
    write_csv("summary.csv", summary)
    write_csv("per_instance.csv", per_instance)
    write_csv("paired_runtime.csv", paired)
    write_csv("paired_encoding.csv", encoding_pairs)
    write_csv("paired_sizes.csv", size_pairs)
    write_csv("overruns.csv", anomalies)

    write_tex("sources.tex", [f"{s['dataset']} & {esc(s['file'])} & {s['instances']} & {s['rows']} & {s['optimal']} & {s['timeout']} \\\\" for s in source_info])
    for d in SOURCES:
        ss = [s for s in summary if s["dataset"] == d]
        write_tex(f"summary_{d}.tex", [
            f"{LABELS[s['method']]} & {s['encoding']} & {fmt(s['mean_optimal_instances'],1)} & {fmt(s['timeout_percent'],1)} & {fmt(s['mean_wall_s'])} & {fmt(s['mean_par2_s'])} & {s['both_optimal']} & {s['any_optimal']} \\\\" for s in ss])
        write_tex(f"statistics_{d}.tex", [
            f"{LABELS[s['method']]} & {s['encoding']} & {s['stats_runs']}/{s['runs']} & {fmt(s['mean_variables'],0)} & {fmt(s['mean_clauses'],0)} & {fmt(s['final_peak_percent'],1)} \\\\" for s in ss])
    write_tex("paired.tex", [
        f"{p['dataset']} & {p['encoding']} & {LABELS[p['method_a']]} / {LABELS[p['method_b']]} & {p['common_instances']} & {fmt(p['mean_a_s'])} & {fmt(p['mean_b_s'])} & {fmt(p['ratio_a_over_b'])} \\\\" for p in paired if p['dataset'] == '1993'])
    write_tex("paired_encoding.tex", [f"{p['dataset']} & {LABELS[p['method']]} & {p['common_instances']} & {fmt(p['mean_pairwise_s'])} & {fmt(p['mean_staircase_s'])} & {fmt(p['ratio_pairwise_over_staircase'])} \\\\" for p in encoding_pairs])
    write_tex("paired_sizes.tex", [f"{p['dataset']} & {LABELS[p['method']]} & {p['common_instances']} & {fmt(p['variables_pairwise'],0)} & {fmt(p['variables_staircase'],0)} & {fmt(p['clauses_pairwise'],0)} & {fmt(p['clauses_staircase'],0)} & {fmt(p['clause_reduction_percent'],1)} \\\\" for p in size_pairs])
    write_tex("overruns.tex", [f"{r['dataset']} & {esc(r['instance'].removesuffix('.3pm'))} & {LABELS[r['method']]} & {r['encoding']} & {fmt(r['runtime'])} \\\\" for r in anomalies])

    family_rows = []
    for fam in ["BUXEY", "GUNTHER", "LUTZ2", "SAWYER30", "WARNECKE"]:
        insts = {i for (d, i) in instances if d == "1993" and i.startswith(fam + "-")}
        vals = [sum(r["optimal"] for r in by_config["1993", m, e] if r["instance"] in insts) / len(SOURCES["1993"]) for m, e in CONFIGS]
        family_rows.append(f"{fam} & {len(insts)} & " + " & ".join(fmt(x,1) for x in vals) + r" \\")
    family_rows.append("Toàn bộ & 130 & " + " & ".join(fmt(s["mean_optimal_instances"],1) for s in summary if s["dataset"] == "1993") + r" \\")
    write_tex("families.tex", family_rows)

    for d in SOURCES:
        body = []
        for (dd, inst), rr in sorted(by_inst.items(), key=lambda kv:
            (kv[0][0], [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', kv[0][1])])):
            if dd != d:
                continue
            ins = instances[d, inst]
            name = inst.removesuffix(".3pm")
            if d == "2013":
                name = name.replace("instance_n=20_", "")
            known = next((r["peak"] for r in rr if r["optimal"]), None)
            cells = [esc(name), f"{ins.n}/{ins.stations}/{ins.cycle}", str(known) if known is not None else "--"]
            for m, e in CONFIGS:
                pp = next(p for p in per_instance if (p["dataset"], p["instance"], p["method"], p["encoding"]) == (d, inst, m, e))
                cells.append(f"{fmt(pp['mean_wall_s'])}({pp['optimal_runs']})")
            body.append(" & ".join(cells) + r" \\")
        write_tex(f"detail_{d}.tex", body)
    plots(summary, per_instance, paired, by_inst)
    print(json.dumps(dict(datasets=metadata, total_runs=len(rows), optimal=manifest["total_optimal"],
        severe_overruns=len(anomalies), source_csvs=len(source_info)), ensure_ascii=True))


def plots(summary, per_instance, paired, by_inst):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "mathtext.fontset": "dejavusans",
        "pdf.fonttype": 42, "axes.titleweight": "normal", "axes.titlesize": 10,
        "legend.fontsize": 8})
    colors = ["#386cb0", "#e28d26", "#2b8c69"]
    def save(fig, name):
        fig.savefig(OUT / (name + ".pdf"), bbox_inches="tight", pad_inches=.08)
        fig.savefig(OUT / (name + ".png"), dpi=190, bbox_inches="tight", pad_inches=.08)
        plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.15), layout="constrained")
    for ax, d in zip(axes, SOURCES):
        for j, e in enumerate(ENCODINGS):
            vv = [next(s["optimal_percent"] for s in summary if (s["dataset"], s["method"], s["encoding"]) == (d, m, e)) for m in METHODS]
            bars = ax.bar([i + (j - .5) * .35 for i in range(3)], vv, width=.34,
                label=e, color=["#386cb0", "#2b8c69"][j])
            ax.bar_label(bars, fmt="%.1f", fontsize=8, padding=3)
        ax.set(xticks=range(3), xticklabels=["Multiple", "Incremental", "MaxSAT"],
            ylim=(0, 100), ylabel="Tỉ lệ OPTIMAL (%)", title=f"Bộ {d} | một lượt 36 s")
        ax.tick_params(axis="x", rotation=12)
        ax.legend(loc="upper left")
    save(fig, "optimal_rates")

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.25), layout="constrained")
    for ax, d in zip(axes, SOURCES):
        for j, (m, e) in enumerate(CONFIGS):
            tt = sorted(p["mean_wall_s"] for p in per_instance if p["dataset"] == d and p["method"] == m and p["encoding"] == e and p["optimal_runs"] == len(SOURCES[d]))
            if tt:
                ax.plot(range(1, len(tt)+1), tt, label=f"{LABELS[m]} / {'P' if e == 'pairwise' else 'S'}",
                    color=colors[j//2], linestyle="--" if j%2 == 0 else "-", linewidth=1.35)
        ax.set(yscale="log", ylim=(.1, 40), xlabel="Số bộ tối ưu",
            ylabel="Thời gian (s)", title=f"Bộ {d} | một lượt 36 s")
        ax.axhline(36, color="#999999", linewidth=.7, linestyle=":")
        ax.legend(fontsize=7, loc="lower right")
    save(fig, "cactus_both_optimal")

    fig, ax = plt.subplots(figsize=(5.7, 3.8), layout="constrained")
    for j, m in enumerate(METHODS):
        pairs = []
        for (d, inst), rr in by_inst.items():
            if d != "1993":
                continue
            a = [r for r in rr if r["method"] == m and r["encoding"] == "pairwise"]
            b = [r for r in rr if r["method"] == m and r["encoding"] == "staircase"]
            if all(r["optimal"] for r in a+b):
                pairs.append((mean(r["runtime"] for r in a), mean(r["runtime"] for r in b)))
        ax.scatter([p[0] for p in pairs], [p[1] for p in pairs], s=17, alpha=.7,
            color=colors[j], label=f"{LABELS[m]} (n={len(pairs)})", linewidths=0)
    ax.plot([.1, 40], [.1, 40], color="#777777", linewidth=.8, linestyle="--")
    ax.set(xscale="log", yscale="log", xlim=(.1,40), ylim=(.1,40),
        xlabel="Pairwise: thời gian TB (s)", ylabel="Staircase: thời gian TB (s)",
        title="Bộ 1993 | cùng tối ưu ở cả hai mã hóa")
    ax.legend(fontsize=8, loc="upper left")
    save(fig, "encoding_scatter")


if __name__ == "__main__":
    main()
