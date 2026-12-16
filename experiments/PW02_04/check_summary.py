"""Check saved classification labels, without treating them as raw measurements."""
import argparse
import csv
from pathlib import Path

from model import HERE, MODES, PARAMS, PROBES


def predict(case, mode, param, shared):
    if param.startswith("S"):
        return "DIV" if (case, param) in {("PW03", "S11"), ("PW04", "S21")} else "ONE"
    if mode != "RESP" and param == "a2":
        return "ZERO"
    if mode == "RESP" or not shared:
        return "DIV" if case == "PW02_" + param else "ONE"
    if case == "PW02_a1" or (case, param) in {("PW03", "b1"), ("PW04", "b2")}:
        return "DIV"
    return "ONE"


def check(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    expected = {(case, mode) for case in PROBES for mode in MODES[:3]}
    if len(rows) != len(expected) or {(r["case"], r["mode"]) for r in rows} != expected:
        raise ValueError("Expected 6 distinct probes x 3 modes")
    diff = {"A": [], "B": []}
    decisive = []
    for row in rows:
        for p in PARAMS:
            case, mode, actual = row["case"], row["mode"], row[p]
            a = predict(case, mode, p, False)
            b = predict(case, mode, p, True)
            if a != b:
                decisive.append((mode, actual, a, b))
            for key, pred in (("A", a), ("B", b)):
                if actual != pred:
                    diff[key].append((case, mode, p, actual, pred))
    for key, fail in diff.items():
        print(f"{key}: {len(fail)} mismatches / {len(rows)*len(PARAMS)} labels")
        for case, mode, p, obs, pred in fail:
            print(f"  {case} {mode} {p}: observed {obs}, predicted {pred}")
    for mode in ("ACT", "MATC"):
        pairs = [x for x in decisive if x[0] == mode]
        print(mode, "discriminating labels:", len(pairs),
              "A:", sum(x[1] == x[2] for x in pairs), "B:", sum(x[1] == x[3] for x in pairs))
    return diff


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, default=HERE/"results/run01/summary.csv")
    check(parser.parse_args().path)
