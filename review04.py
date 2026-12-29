"""Replay evidence offline in a trusted DEV04 checkout. No extraction or native execution."""

import argparse
import hashlib
from itertools import combinations
import json
import os
from pathlib import Path
import zipfile

import cert04
import corpus04
import cover04
import whole04
from optgates04 import _HIST


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(items):
    obj = dict(items)
    require(len(obj) == len(items), "duplicate JSON key")
    return obj


def load(data):
    return json.loads(data, object_pairs_hook=unique)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def validate_files(z):
    names = z.namelist()
    require(len(names) == len(set(names)) and all(
        n not in ("", ".", "..") and not any(ch in n for ch in "/\\:") for n in names),
        "expected unique, flat audit names")
    manifest = load(z.read("manifest.json"))
    require(isinstance(manifest, dict) and "manifest.json" not in manifest
            and set(names) == set(manifest) | {"manifest.json"}, "manifest membership")
    for name, expected in manifest.items():
        h = hashlib.sha256()
        with z.open(name) as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                h.update(chunk)
        require(h.hexdigest() == expected, f"SHA256 mismatch for {name}")
    return manifest


def identity(spec, summary):
    from math_sprint import sources
    previous = Path.cwd()
    try:
        os.chdir(Path(__file__).resolve().parent)
        require(canonical(sources()) == canonical(spec), "source differs from local release or checkout")
    finally:
        os.chdir(previous)
    require(hashlib.sha256(canonical(spec)).hexdigest() == summary["source_digest"],
            "summary source digest")
    return spec["commit"]


def replay(row, expected_case=None, exact=True):
    case, answer = row["case"], row["answer"]
    if expected_case is not None:
        require(canonical(case) == canonical(expected_case), "case identity")
    status = cert04.verify(case, answer)
    optimum = cert04.solve(case)
    require(answer["lower"] <= optimum <= answer["upper"], "optimum outside proof bounds")
    require(row.get("optimum", optimum) == optimum, "recorded optimum")
    if exact:
        require(status == "CERTIFIED", "uncertified fixed case")
    return status


def controls(data):
    known = list(whole04.controls())
    pairs = list(whole04.examples())
    require(len(known) == 28 and len(pairs) == 2, "control catalog")
    for row, expected in zip(data["controls"], known, strict=True):
        replay(row, expected)
    for row, pair in zip(data["edge_additions"], pairs, strict=True):
        for k in ("before", "after"):
            replay(row[k], pair[k])
        added = [e for e in pair["after"]["edges"] if e not in pair["before"]["edges"]]
        require(added == [row["added_edge"]] and row["reason"] == pair["reason"]
                and row["delta"] == pair["after"]["expected"] - pair["before"]["expected"],
                "edge-addition example")
    zero = data["zero_budget"]
    cycle = next(c for c in known if c["family"] == "cycle_5")
    require(replay(zero, cycle, False) == zero["status"] == "HOLD_BUDGET"
            and zero["answer"]["proof"] == [[31, 0]] and zero["answer"]["lower"] == 2,
            "zero-budget five-cycle")
    return len(known) + 2 * len(pairs) + 1


def census(data):
    samples = total = 0
    for n, (order, hist) in enumerate(zip(data["orders"], _HIST, strict=True)):
        pairs = list(combinations(range(n), 2))
        size = 1 << len(pairs)
        require(order["n"] == n and tuple(order["optimum_counts_by_k"]) == hist
                and order["labeled"] == size and order["certified"] == sum(hist)
                and order["excluded_k4"] == size - sum(hist), "census counts")
        total += sum(hist)
        for name in ("smallest_optimum", "most_nodes"):
            row = order["samples"][name]
            code = row["edge_code"]
            require(type(code) is int and 0 <= code < size, "edge code")
            edges = [list(e) for i, e in enumerate(pairs) if code & (1 << i)]
            replay(row, dict(n=n, edges=edges, family="labeled"))
            if name == "smallest_optimum":
                require(row["optimum"] == next(k for k, v in enumerate(hist) if v), "minimum optimum")
            samples += 1
    require(data["summary"]["certified"] == total == 28659, "census total")
    return samples


def anchors(state):
    count = cases = 0
    for family, stats in state["families"].items():
        cases += stats["cases"]
        for metric in ("gap", "greedy_loss", "optimal_count"):
            best = stats["best_" + metric]
            seed = best["seed"]
            case = corpus04.sample(seed)
            require(seed < state["next"] and canonical(case) == canonical(best["case"])
                    and case["family"] == family, "anchor seed")
            ref = cover04.solve(case["n"], case["edges"], case["anchors"])
            occupied = greedy = 0
            for edge in ref["pairs"]:
                if not occupied & edge:
                    occupied |= edge
                    greedy += 1
            require(canonical(dict(ref, greedy=greedy)) == canonical(best["certificate"]),
                    "anchor certificate")
            matching = len(ref["matching"])
            values = dict(gap=ref["min_delete"] - ref["forced"].bit_count() - matching,
                          greedy_loss=matching - greedy, optimal_count=ref["optimal_count"])
            hist = stats[metric + "_hist"]
            require(values[metric] == best["value"] == max(map(int, hist))
                    and all(type(v) is int and v > 0 for v in hist.values())
                    and sum(hist.values()) == stats["cases"], "anchor metric")
            count += 1
    require(cases == state["next"] and count == 15, "anchor totals")
    return count


def review(path):
    with zipfile.ZipFile(path) as z:
        files = validate_files(z)
        def read(name):
            return load(z.read(name))
        s = read("summary.json")
        require(s["schema"].startswith("rc13.dev04.audit.") and "synthetic" in s["scope"].lower(),
                "wrong audit scope")
        target = s["target_seconds"]
        require(type(target) is int and target > 0
                and s["run_mode"] == ("research" if target >= 1200 else "smoke"), "target and mode")
        passed = s["status"] == "PASS"
        require(passed or s["status"] == "HOLD", "unknown run status")
        if "gates.jsonl" in files:
            rows = [load(line) for line in z.read("gates.jsonl").splitlines() if line]
            require(canonical(rows) == canonical(s["gates"]), "gate log differs from summary")
        if passed:
            require(len(s["gates"]) == 22 and not s["error"] and all(
                g["status"] == "PASS" and g["index"] == i
                for i, g in enumerate(s["gates"], 1)), "inconsistent PASS")
            require({"whole_controls.json", "whole_census.json", "search.json", "whole_search.json", "transitions.json", "findings.md", "telemetry.jsonl", "gates.jsonl"} <= files.keys(),
                    "missing fixed results")
        out = dict(archive_files=len(files), commit=identity(read("source.json"), s),
                   reported_status=s["status"], target_seconds=target, mode=s["run_mode"],
                   owner_acceptance="separate decision")
        if "whole_controls.json" in files:
            out["controls_replayed"] = controls(read("whole_controls.json"))
        if "whole_census.json" in files:
            out["census_samples_replayed"] = census(read("whole_census.json"))
        if "whole_search.json" in files:
            counts = {"CERTIFIED": 0, "HOLD_BUDGET": 0}
            state = read("whole_search.json")
            from research04 import check_totals
            check_totals(state)
            if passed:
                require(state["complete"] and len(state["records"]) == 6 and len(state["families"]) == 6
                        and all(f["holds"]==0 for f in state["families"].values()),"whole totals")
            for row in state["records"]:
                require(row["independent"] == cert04.solve(row["case"]) and
                        row["status"] == cert04.verify(row["case"],row["answer"]), "whole disposition")
                counts[replay(row, whole04.sample(row["seed"]), False)] += 1
            out["whole_search_replayed"] = counts
        if "transitions.json" in files:
            import transitions04, tempfile
            with tempfile.TemporaryDirectory() as root:
                again = transitions04.run(Path(root))
                require(again == read("transitions.json")["summary"],"transition census")
                require(canonical(load((Path(root)/"transitions.json").read_bytes())) ==
                        canonical(read("transitions.json")), "transition witnesses")
                out["transitions_recomputed"] = again["total_additions"]
        if "search.json" in files:
            state = read("search.json")
            require(not passed or state["complete"] is True, "incomplete anchor sweep")
            out["anchor_extrema_replayed"] = anchors(state)
        return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit_zip", type=Path)
    try:
        result = review(parser.parse_args().audit_zip)
    except Exception as exc:
        raise SystemExit(f"DEV04 review failed | {exc}") from exc
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["reported_status"] == "PASS" else 1)
