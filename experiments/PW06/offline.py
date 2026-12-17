"""Finite, deterministic offline checks and negative controls."""
from dataclasses import replace

from model import correct8, correct10, error, inverse_terms, measured, to8, to10
from reference import CASES, DUT, JOINT, network, random_cases, solt

TOL = 1e-11
SEED = 80610
COUNT = 1000


def compare(e, dut):
    t = solt(e)
    eight = to8(t)
    waves = network(e, dut)
    other = to8(t, g=.67+.38j)
    return {
        "8to10": error(vars(to10(e)).values(), vars(t).values()),
        "10to8": error(e.normalized(), eight.normalized()),
        "8coeff": error(vars(e).values(), vars(to8(t, g=e.e23)).values()),
        "roundtrip": error(vars(to10(eight)).values(), vars(t).values()),
        "S10": error(correct10(to10(e), measured(waves)), dut),
        "S8": error(correct8(eight, waves), dut),
        "scale": error(correct8(other, waves), dut),
    }


def negative_controls():
    t = solt(JOINT)
    bad = replace(t, tf=1.01*t.tf)
    mismatch = inverse_terms(bad)[-1]
    try:
        to8(bad)
    except ValueError as exc:
        if "inconsistent k" not in str(exc):
            raise
    else:
        raise AssertionError("inconsistent transmission accepted")
    changed = network(replace(JOINT, gf=-.2j, gr=.14))
    stale = error(correct10(t, measured(changed)), DUT)
    live = error(correct8(to8(t), changed), DUT)
    swapped = error(correct10(to10(replace(JOINT, gr=JOINT.gf, gf=JOINT.gr)),
                              measured(network(JOINT))), DUT)
    if min(mismatch, stale, swapped) < 1e-3 or live > TOL:
        raise AssertionError("negative control failed")
    return [f"REJECT ETF*1.01 r_k={mismatch:.6g}",
            f"DETECTED swapped switches S10={swapped:.6g}",
            f"DETECTED changed termination stale_S10={stale:.6g} live_S8={live:.6g}"]


def verify(count=COUNT, seed=SEED):
    if count < 1:
        raise ValueError("positive trial count required")
    results = [(name, compare(e, DUT)) for name, e in CASES]
    peaks = dict.fromkeys(results[0][1], 0.)
    for e, s in random_cases(count, seed):
        for key, value in compare(e, s).items():
            peaks[key] = max(peaks[key], value)
    results.append(("RANDOM_MAX", peaks))
    lines = [f"PW06 SYNTHETIC SOLT + nodal reference seed={seed} random={count} tol={TOL:g}",
             f"{'case':12}"+"".join(f"{k:>12}" for k in peaks)]
    for name, values in results:
        lines.append(f"{name:12}"+"".join(f"{x:12.3e}" for x in values.values()))
        if max(values.values()) > TOL:
            raise AssertionError(lines[-1])
    return "\n".join([*lines, *negative_controls(), "OFFLINE PASS"])+"\n"
