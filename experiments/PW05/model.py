"""Joint complex error-term hypotheses. No VISA dependency."""
from pathlib import Path
import csv
import json
from cmath import exp

from experiments.PW02_04.model import (
    FREQ, MODES, PARAMS, UNITY, WAVES, S, vector_file, read_complex, write_csv,
)

HERE = Path(__file__).resolve().parent
TOL = 1e-4
READ_TOL = 1e-6
EPS = 1e-9
SP = tuple(S)
G, KB, KA2, KT = [f"ResponseTracking({w})" for w in WAVES]
R, T = "ReflectionTracking(1,1)", "TransmissionTracking(2,1)"
D, ES, EL = "Directivity(1,1)", "SourceMatch(1,1)", "LoadMatch(2,1)"
DR, SR, LR = "Directivity(2,2)", "SourceMatch(2,2)", "LoadMatch(1,2)"
RR, TR = "ReflectionTracking(2,2)", "TransmissionTracking(1,2)"

TRACK = {G: 2, R: .8+.3j, T: .7+.2j}
OTHER_RX = {KB: .7+.2j, KA2: .9-.25j, KT: 1.3-.1j}
MATCH = {D: .05+.02j, ES: .2-.1j, EL: .15+.1j}
ALL = {**TRACK, **OTHER_RX, **MATCH}
REVERSE = {DR: -.04+.03j, SR: -.12+.07j, LR: .11+.06j, RR: 1.1-.2j, TR: .9+.15j}
DESCRIPTION = {
    "BASE": "Unity calibration and raw DUT check",
    "CANCEL": "g=2, r=0.5, t=j: reflection cancels, transmission rotates",
    "TRACK": "Joint reference, reflection and transmission tracking",
    "DIRECT": "Add directivity to isolate subtraction order",
    "SOURCE": "Add source match to isolate the incident-wave feedback term",
    "LOAD": "Add load match only to TRACK, with source match zero",
    "JOINT": "All forward terms and independent receiver tracking",
    "RX_SWAP": "Change only the three nonreference response terms from JOINT",
    "REVERSE": "Change only reverse S correction terms from JOINT",
    "PHASE": "Eleven distinct complex joint settings, including reverse terms",
    "END": "Return to unity and check drift",
}
BLOCKS = tuple(DESCRIPTION)


def setting(block, i):
    cases = {
        "BASE": {}, "END": {}, "CANCEL": {G: 2, R: .5, T: 1j},
        "TRACK": TRACK, "DIRECT": {**TRACK, D: MATCH[D]},
        "SOURCE": {**TRACK, D: MATCH[D], ES: MATCH[ES]},
        "LOAD": {**TRACK, EL: MATCH[EL]}, "JOINT": ALL,
        "RX_SWAP": {**ALL, KB: 1.2-.3j, KA2: -.6+.5j, KT: .45+.4j},
        "REVERSE": {**ALL, **REVERSE},
        "PHASE": {k: v*(.7+.04*i)*exp(1j*(i-5)*(.13+.031*j))
                  for j, (k, v) in enumerate({**ALL, **REVERSE}.items())},
    }
    return {**UNITY, **cases[block]}


def plan(block):
    settings = [setting(block, i) for i in range(len(FREQ))]
    return {k: tuple(row[k] for row in settings) for k in UNITY}


def export():
    (HERE/"tracking.s2p").write_text(vector_file(), encoding="ascii")
    write_csv(HERE/"plan.csv", ["case", "Hz", *[k+"_"+c for k in UNITY for c in ("re","im")]],
              ([b, f, *[round(x, 12) for z in setting(b, i).values() for x in (z.real, z.imag)]]
               for b in BLOCKS for i, f in enumerate(FREQ)))


def corrected_s(raw, e):
    """Solve B=S A for two source states using both directions' own match terms."""
    b11 = (raw["S11"]-e[D])/e[R]
    b21 = raw["S21"]/e[T]
    b12 = raw["S12"]/e[TR]
    b22 = (raw["S22"]-e[DR])/e[RR]
    a11, a21 = 1+e[ES]*b11, e[EL]*b21
    a12, a22 = e[LR]*b12, 1+e[SR]*b22
    det = a11*a22-a12*a21
    if abs(det) < EPS:
        raise ValueError("Singular incident-wave matrix")
    return dict(zip(SP, ((b11*a22-b12*a21)/det, (b21*a22-b22*a21)/det,
                         (b12*a11-b11*a12)/det, (b22*a11-b21*a12)/det)))


def response(raw, e):
    return {w: raw[w]/e[f"ResponseTracking({w})"] for w in WAVES}


def actual(raw, e, candidate="PRODUCT"):
    ref, refl, thru = raw["a1"], raw["b1"], raw["b2"]
    g, r, t, d = e[G], e[R], e[T], e[D]
    incident = ref/g
    b1 = (refl-d*ref)/(g*r)
    b2 = thru/(g*t)
    if candidate == "D_AFTER_R":
        b1 = (refl/r-d*ref)/g
    elif candidate == "D_AFTER_G":
        b1 = (refl/g-d*ref)/r
    elif candidate == "RX_LOCAL":
        b1, b2 = (refl-d*ref)/e[KB], thru/e[KT]
    elif candidate == "NO_G":
        b1, b2 = (refl-d*ref)/r, thru/t
    elif candidate not in CANDIDATES:
        raise ValueError(candidate)
    a1 = incident + e[ES]*b1
    a2 = e[EL]*b2
    if candidate == "SOURCE_MINUS":
        a1 = incident - e[ES]*b1
    elif candidate == "LOAD_FROM_SR":
        a2 = e[SR]*b2
    return dict(a1=a1, b1=b1, a2=a2, b2=b2)


CANDIDATES = ("PRODUCT", "D_AFTER_R", "D_AFTER_G", "RX_LOCAL", "NO_G",
              "SOURCE_MINUS", "LOAD_FROM_SR")


def matched(a1, s):
    return dict(a1=a1, b1=s["S11"]*a1, a2=0j, b2=s["S21"]*a1)


def load(folder):
    samples, terms = {}, {}
    with (folder/"terms.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["case"], int(row["Hz"])
            name = row["term"]
            group = terms.setdefault(key, {})
            if name in group:
                raise ValueError(f"Duplicate term {key} {name}")
            group[name] = (read_complex(row, "set"), read_complex(row, "read"))
    with (folder/"samples.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["case"], int(row["Hz"]), row["mode"]
            name = row["param"]
            group = samples.setdefault(key, {})
            if name in group:
                raise ValueError(f"Duplicate reading {key} {name}")
            group[name] = (read_complex(row, "raw"), read_complex(row, "corrected"))
    wanted = {(b, f) for b in BLOCKS for f in FREQ}
    if set(terms) != wanted or set(samples) != {(*k, m) for k in wanted for m in MODES}:
        raise ValueError("Unexpected or missing PW05 blocks, modes or frequencies")
    readbacks = {}
    for b in BLOCKS:
        for i, f in enumerate(FREQ):
            block = terms[b, f]
            if set(block) != set(UNITY):
                raise ValueError(f"Incomplete or unknown terms: {b} {f}")
            for name, target in setting(b, i).items():
                if any(abs(x-target)>READ_TOL for x in block[name]):
                    raise ValueError(f"CalSet mismatch: {b} {f} {name}")
            readbacks[b,f] = {name: pair[1] for name, pair in block.items()}
            for mode in MODES:
                if set(samples[b,f,mode]) != set(PARAMS):
                    raise ValueError(f"Incomplete or unknown measurements: {b} {f} {mode}")
    return samples, readbacks


def unpack(group):
    return ({p: z[0] for p, z in group.items()}, {p: z[1] for p, z in group.items()})


def worst(observed, predicted):
    return max(abs(observed[p]-v) for p, v in predicted.items())


def normalized(raw, y):
    return {w: y[w]/raw["a1"] for w in WAVES}


def examine(samples, block, f, e):
    """Compare complex values against RDATA of each sweep, preserving its own phase."""
    details, flags = [], set()
    errors = {k: 0. for k in ("raw", "repeat", "S", "RESP", "ACT", "MATC", "MATC_local")}
    scores = dict.fromkeys(CANDIDATES, 0.)
    values = {}
    for mode in MODES:
        raw, y = unpack(samples[block, f, mode])
        base, _ = unpack(samples["BASE", f, mode])
        scale = abs(raw["a1"])
        if min(scale, abs(base["a1"])) < EPS:
            raise ValueError(f"No a1 reference: {block} {mode} {f}")
        raw_err = max(worst(raw, S), abs(raw["b1"]/raw["a1"]-S["S11"]),
                      abs(raw["b2"]/raw["a1"]-S["S21"]),
                      max(abs(abs(raw[w])-abs(base[w]))/abs(base["a1"]) for w in WAVES))
        errors["raw"] = max(errors["raw"], raw_err)
        if raw_err > TOL:
            flags.add("RAW")
        values[mode] = normalized(raw, y)
        sp = corrected_s(raw, e)
        wave_mode = "ACT" if mode == "ACT2" else mode
        if mode == "RESP":
            waves = response(raw, e)
        elif mode == "MATC":
            waves = matched(actual(raw, e)["a1"], sp)
            # Isolate MATC if the end-to-end S or ACT prediction fails.
            local = matched(values["ACT"]["a1"], y)
            errors["MATC_local"] = worst(values[mode], local)
        else:
            waves = actual(raw, e)
            for name in CANDIDATES:
                scores[name] = max(scores[name], worst(y, actual(raw, e, name))/scale)
        for p, pred in {**sp, **waves}.items():
            key = "S" if p in SP else wave_mode
            err = abs(y[p]-pred)/(1 if p in SP else scale)
            errors[key] = max(errors[key], err)
            details.append([block, f, mode, p, y[p].real, y[p].imag, pred.real, pred.imag, err])
    errors["repeat"] = max(worst(values["ACT"], values["ACT2"]),
                           max(abs(samples[block,f,"ACT"][p][1]-samples[block,f,"ACT2"][p][1])
                               for p in SP))
    if errors["repeat"] > TOL:
        flags.add("REPEAT")
    if block in ("BASE", "END") and max(errors.values()) > TOL:
        flags.add(block)
    return details, errors, scores, flags


def analyze(folder):
    samples, readbacks = load(folder)
    summaries, details, points = [], [], []
    totals = dict.fromkeys(CANDIDATES, 0.)
    for block in BLOCKS:
        maxima, flags = {}, set()
        for f in FREQ:
            rows, errors, scores, warnings = examine(samples, block, f, readbacks[block,f])
            details.extend(rows)
            flags.update(warnings)
            for key, err in errors.items():
                maxima[key] = max(maxima.get(key, 0.), err)
            for key, err in scores.items():
                totals[key] = max(totals[key], err)
            points.append([block, f, *errors.values(), *scores.values(), "+".join(sorted(warnings))])
        status = "CONSISTENT" if max(maxima.values()) <= TOL else "DEVIATION"
        summaries.append(dict(case=block, status="CHECK" if flags else status,
                              **maxima, flags="+".join(sorted(flags))))
    invalid = any(r["status"] == "CHECK" for r in summaries)
    if invalid:
        for row in summaries:
            if not row["flags"]:
                row.update(status="CHECK", flags="RUN_CONTROL")
    write_csv(folder/"details.csv",
              ["case","Hz","mode","param","obs_re","obs_im","pred_re","pred_im","error"], details)
    write_csv(folder/"points.csv", ["case","Hz",*maxima,*CANDIDATES,"flags"], points)
    write_csv(folder/"summary.csv", list(summaries[0]), [list(r.values()) for r in summaries])
    ranking = sorted(totals.items(), key=lambda pair: pair[1])
    candidates = [[name, value, "CHECK" if invalid else ("FIT" if value <= TOL else "REJECT")]
                  for name, value in ranking]
    write_csv(folder/"candidates.csv", ["ACT_model","max_error","result"], candidates)
    info_path = folder/"run.json"
    meta = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
    report = [f"PW05 {meta.get('model','unknown')} firmware={meta.get('firmware','unknown')} "
              f"mode={meta.get('mode','unknown')} tol={TOL:g}", ",".join(summaries[0])]
    for row in summaries:
        report.append(",".join(f"{v:.6g}" if isinstance(v, float) else v for v in row.values()))
    report.append("ACT_model,max_error,result")
    for name, score, label in candidates:
        report.append(f"{name},{score:.6g},{label}")
    text = "\n".join(report)+"\n"
    (folder/"report.txt").write_text(text, encoding="utf-8")
    print(text, end="")
    print("Results:", folder)
    return summaries
