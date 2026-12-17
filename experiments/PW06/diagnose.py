"""Read-only PW06 diagnostics. No VISA, data edits or network access."""
import argparse
from dataclasses import replace
from math import hypot
from pathlib import Path

from model import (SKEYS, WKEYS, Ten, correct8, correct10, divide, dut_columns,
                   error, measured, to8, to10)
from reference import CASES, DUT, network
from simulator import HERE, NAMES, TOL, diagnose, load_run, vector


def separation(e, w):
    # Absolute sine between the two complex incident columns at DUT planes.
    (a, _, c, _), (x, _, z, _) = dut_columns(e, w)
    return divide(abs(a*z-c*x), hypot(abs(a), abs(c))*hypot(abs(x), abs(z)), "DUT input")


def check_summary():
    """Predict run01 summary using a hypothesis, not captured receiver data."""
    lines = (HERE/"results"/"run01"/"report.txt").read_text(encoding="utf-8").splitlines()
    print("HYPOTHESIS ONLY: both reference ratios = 1+0j")
    print("case switch_report switch_pred S8_report S8_pred")
    switches = finite = matched = rank1 = 0
    for (name, e), line in zip(CASES, lines[2:-2], strict=True):
        fields = line.split()
        if fields[0] != name:
            raise ValueError("Unexpected summary order")
        m11, m21, m12, m22 = measured(network(e))
        waves = (1, m11, 1, m21, 1, m12, 1, m22)
        switch = max(abs(1/m21-e.gf), abs(1/m12-e.gr))
        switches += float(fields[7]) == float(f"{switch:.3g}")
        if separation(e, waves) < 1e-8:
            prediction = "RANK1"
            rank1 += 1
        else:
            prediction = f"{error(correct8(e, waves), DUT):.3g}"
            finite += 1
            matched += fields[8] != "NA" and float(fields[8]) == float(prediction)
        print(name, fields[7], f"{switch:.3g}", fields[8], prediction)
    print(f"Rounded matches switch={switches}/{len(CASES)} S8={matched}/{finite} predicted_rank1={rank1}")
    return switches, matched, rank1


def resolve(target, root=HERE/"runs"):
    folder = Path(target)
    if folder.is_dir():
        return folder
    matches = [p for p in root.glob("*") if p.is_dir() and p.name.endswith("_"+target.upper())]
    if len(matches) != 1:
        raise ValueError("Specify the original run directory containing scans.jsonl and run.json")
    return matches[0]


def point(scans, i):
    # Evaluate the same-input calculation separately from the fixed CalSet test.
    metrics = {}
    refs, separations, raw_error, switch_error = [], [], [], []
    observations, observed_s, err8, err10 = [], [], [], []
    try:
        for scan in scans[2:4]:
            w = vector(scan, WKEYS, "RDATA", i)
            t = Ten(**{key: complex(*scan["terms"][name][i]) for key, name in NAMES.items()})
            e = to8(t, tol=1e-5)
            refs.append((divide(w[2], w[0], "a0F"), divide(w[4], w[6], "a3R")))
            gf, gr = divide(w[2], w[3], "b3F"), divide(w[4], w[5], "b0R")
            switch_error.append(error((gf, gr), (e.gf, e.gr)))
            observations.append((scan, e, w, gf, gr))
            separations.append(separation(e, w))
            raw_error.append(error(measured(w), vector(scan, SKEYS, "RDATA", i)))
        metrics.update(refF=refs[0][0], refR=refs[0][1],
                       ref_err=max(error(r, (1, 1)) for r in refs),
                       sep=min(separations), raw=max(raw_error),
                       sw_err=max(switch_error))
        if max(raw_error) > TOL:
            return metrics, "RAW_MISMATCH"
        if min(separations) < 1e-5:
            return metrics, "ILL_CONDITIONED"
        for scan, e, w, gf, gr in observations:
            y = vector(scan, SKEYS, "SDATA", i)
            observed_s.append(y)
            err8.append(error(correct8(e, w), y))
            # Algebraic cross-check using measured ratios, not an independent calibration.
            effective = to10(replace(e, gf=gf, gr=gr))
            err10.append(error(correct10(effective, measured(w)), y))
        metrics.update(four_wave=max(err8), effective10=max(err10), repeat=error(*observed_s))
        if metrics["repeat"] > TOL:
            return metrics, "REPEAT"
        return metrics, "CALC_FIT" if max(*err8, *err10) <= TOL else "CALC_DEVIATION"
    except ValueError as exc:
        return metrics, "INVALID:"+str(exc)


def report(folder):
    info, scans = load_run(folder)
    print(info["calset"], info["firmware"], "TERM8 point diagnostics; original verdict unchanged")
    print("case refF refR ref_err sep switch four_wave effective10 calc original")
    fits = rank = equal = 0
    for i, (name, _) in enumerate(CASES):
        row, status = point(scans, i)
        original = diagnose(scans, i)
        fields = "refF refR ref_err sep sw_err four_wave effective10".split()
        print(name, *(f"{row[k]:.5g}" if k in row else "NA" for k in fields), status, original["status"])
        fits += status == "CALC_FIT"
        rank += status == "ILL_CONDITIONED"
        equal += row.get("ref_err", float("inf")) <= TOL
    print(f"n={len(CASES)} both_refs_near_one={equal} ill_conditioned={rank} calc_fit={fits}")
    return equal, rank, fits


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", nargs="?", help="CalSet name or original run directory")
    parser.add_argument("--summary", action="store_true", help="Only predict archived run01 summary")
    args = parser.parse_args()
    if args.summary and not args.run:
        check_summary()
    elif args.run and not args.summary:
        report(resolve(args.run))
    else:
        parser.error("Specify a run or --summary")
