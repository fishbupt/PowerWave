"""Audit PW05 run01 summary and estimate candidate separation from planned inputs."""
import csv
from math import isfinite
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.PW05 import model as m


def number(s):
    x = float(s)
    if not isfinite(x) or x < 0:
        raise ValueError(f"Invalid residual {s}")
    return x


def separation(candidate):
    # Nominal input only. This does not reconstruct a simulator trace.
    raw = dict(a1=1, b1=m.S["S11"], b2=m.S["S21"])
    gaps = []
    for block in m.BLOCKS:
        for i, f in enumerate(m.FREQ):
            e = m.setting(block, i)
            expected = m.actual(raw, e)
            alternative = m.actual(raw, e, candidate)
            for p in m.WAVES:
                gaps.append((abs(expected[p]-alternative[p]), block, f, p))
    return max(gaps, key=lambda row: row[0])


def check_report():
    lines = (m.HERE/"results/run01/report.txt").read_text(encoding="utf-8-sig").splitlines()
    if lines[0] != f"PW05 N5247B firmware=A.20.95.05 mode=TERM10 tol={m.TOL:g}":
        raise ValueError("Unexpected archived configuration")
    cut = lines.index("ACT_model,max_error,result")
    rows = list(csv.DictReader(lines[1:cut]))
    candidates = list(csv.DictReader(lines[cut:]))
    if tuple(r["case"] for r in rows) != m.BLOCKS:
        raise ValueError("Missing, reordered or duplicated blocks")
    if len(candidates) != len(m.CANDIDATES) or {r["ACT_model"] for r in candidates} != set(m.CANDIDATES):
        raise ValueError("Candidate list differs from PW05")
    maxima = {}
    for key in ("raw", "repeat", "S", "RESP", "ACT", "MATC", "MATC_local"):
        maxima[key] = max(number(r[key]) for r in rows)
        print(f"{key:12s} {maxima[key]:.6g}")
    if max(maxima.values()) > m.TOL or any(r["flags"] or r["status"] != "CONSISTENT" for r in rows):
        raise ValueError("Archived run contains failed checks")
    print("ACT model        reported    nominal gap vs PRODUCT    example at maximum nominal gap")
    for r in candidates:
        name, value = r["ACT_model"], number(r["max_error"])
        fits = value <= m.TOL
        if fits != (name == "PRODUCT") or r["result"] != ("FIT" if fits else "REJECT"):
            raise ValueError(f"Unexpected model verdict: {name}")
        if name == "PRODUCT" and value != maxima["ACT"]:
            raise ValueError("PRODUCT score differs from ACT maximum")
        gap, block, freq, param = separation(name)
        where = f"{block} {freq/1e9:g} GHz {param}" if gap else "-"
        print(f"{name:15s} {value:11.6g}  {gap:12.7g}               {where}")
    print(f"{len(rows)} blocks consistent, PRODUCT uniquely fits the archived summary.")


if __name__ == "__main__":
    check_report()
