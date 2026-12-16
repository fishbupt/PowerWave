"""PW02–04 single-term perturbations. All coefficients are complex voltage ratios."""
import csv
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
FREQ = tuple(range(1_000_000_000, 2_000_000_001, 100_000_000))
Z = (1, 2, .5, 1j, -1j, .8, 1.2, .8+.3j, .7, 1.3, .7+.2j)
S = {"S11": .25+.125j, "S21": .5-.25j, "S12": .125j, "S22": -.125+.1j}
WAVES = ("a1", "b1", "a2", "b2")
PARAMS = (*S, *WAVES)
MODES = ("RESP", "ACT", "MATC", "ACT2")
PROBES = {f"PW02_{w}": f"ResponseTracking({w})" for w in WAVES}
PROBES.update(PW03="ReflectionTracking(1,1)", PW04="TransmissionTracking(2,1)")
BLOCKS = ("BASE", *PROBES, "END")
UNITY = dict.fromkeys(PROBES.values(), 1)
UNITY.update({"ReflectionTracking(2,2)": 1, "TransmissionTracking(1,2)": 1})
for name, pairs in (("Directivity", ("1,1", "2,2")), ("SourceMatch", ("1,1", "2,2")),
                    ("LoadMatch", ("1,2", "2,1")), ("CrossTalk", ("1,2", "2,1"))):
    UNITY.update({f"{name}({p})": 0 for p in pairs})

TOL = 1e-4
EPS = 1e-8
MODELS = {
    "ONE": lambda z: 1,
    "MUL": lambda z: z,
    "DIV": lambda z: 1/z,
    "CONJ_MUL": lambda z: z.conjugate(),
    "CONJ_DIV": lambda z: 1/z.conjugate(),
    "MAG_MUL": lambda z: abs(z),
    "MAG_DIV": lambda z: 1/abs(z),
}


def plan(block):
    return {key: Z if key == PROBES.get(block) else (value,)*len(FREQ)
            for key, value in UNITY.items()}


def vector_file():
    values = " ".join(f"{x:g}" for z in S.values() for x in (z.real, z.imag))
    return "! Synthetic constant two-port. S11 S21 S12 S22\n# Hz S RI R 50\n" + "".join(
        f"{f} {values}\n" for f in FREQ)


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def export_plan(folder):
    (folder/"tracking.s2p").write_text(vector_file(), encoding="ascii")
    write_csv(folder/"plan.csv", ["case", "term", "Hz", "z_re", "z_im"],
              ((b, term, f, z.real, z.imag) for b, term in PROBES.items()
               for f, z in zip(FREQ, Z, strict=True)))


def fit(gains):
    """Minimax complex residual across all points. Never rank a missing or zero denominator."""
    scores = {name: max(abs(h-fn(z)) for h, z in zip(gains, Z, strict=True))
              for name, fn in MODELS.items()}
    hits = [name for name, err in scores.items() if err <= TOL]
    label = hits[0] if len(hits) == 1 else ("AMBIGUOUS" if hits else "OTHER")
    return label, min(scores.values()), scores


def read_complex(row, key):
    z = complex(float(row[key+"_re"]), float(row[key+"_im"]))
    if not math.isfinite(abs(z)) or abs(z) > 1e20:
        raise ValueError(f"Invalid {key} in {row}")
    return z


def load(folder):
    samples, terms = {}, {}
    with (folder/"samples.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = row["case"], row["mode"], row["param"], int(row["Hz"])
            if key in samples:
                raise ValueError(f"Duplicate reading {key}")
            samples[key] = read_complex(row, "raw"), read_complex(row, "corrected")
    with (folder/"terms.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = row["case"], row["term"], int(row["Hz"])
            if key in terms:
                raise ValueError(f"Duplicate term {key}")
            terms[key] = read_complex(row, "read")
    for b in BLOCKS:
        for term, vector in plan(b).items():
            for freq, z in zip(FREQ, vector, strict=True):
                if abs(terms[b, term, freq] - z) > 1e-6:
                    raise ValueError(f"Unexpected CalSet readback {b} {term} {freq}")
        for mode in MODES:
            for p in PARAMS:
                for freq in FREQ:
                    if (b, mode, p, freq) not in samples:
                        raise ValueError(f"Missing reading {b} {mode} {p} {freq}")
    return samples


def preflight(data):
    # Check the simulator's S2P mapping before assigning any algorithm labels.
    for mode in MODES:
        for f in FREQ:
            for param, target in S.items():
                raw, corrected = data["BASE", mode, param, f]
                if max(abs(raw-target), abs(corrected-target)) > TOL:
                    raise ValueError(f"Dummy DUT / unity S mismatch: {mode}, {param}, {f}")
            x = data["BASE", mode, "a1", f][0]
            if abs(x) < EPS:
                raise ValueError("No incident reference")
            for p, target in (("b1", S["S11"]), ("b2", S["S21"])):
                if abs(data["BASE", mode, p, f][0]/x-target) > TOL:
                    raise ValueError(f"Raw receiver mapping mismatch: {mode}, {p}, {f}")


def compare(data, block, mode, param):
    gains = []
    flags = set()
    zero = 0
    for f in FREQ:
        raw, y = data[block, mode, param, f]
        r0, y0 = data["BASE", mode, param, f]
        re, ye = data["END", mode, param, f]
        # Compare corrected/raw from the same sweep to avoid cross-sweep phase offsets.
        if abs(abs(raw)-abs(r0)) > TOL or abs(abs(re)-abs(r0)) > TOL:
            flags.add("RAW_DRIFT")
        if mode == "ACT":
            rr, yr = data[block, "ACT2", param, f]
            if abs(abs(rr)-abs(raw)) > TOL or abs(yr*raw-y*rr) > TOL*max(abs(rr*raw), EPS):
                flags.add("ACT_REPEAT")
        if min(abs(raw), abs(r0), abs(re)) < EPS:
            flags.add("RAW_ZERO")
            continue
        if abs(ye/re-y0/r0) > TOL:
            flags.add("END_DRIFT")
        if abs(y0) < EPS:
            if abs(y) < EPS:
                zero += 1
            else:
                flags.add("ZERO_BASE")
            continue
        gains.append((y/raw)/(y0/r0))
    if flags:
        return "CHECK_" + "+".join(sorted(flags)), None, {}, []
    if zero:
        return ("ZERO" if zero == len(FREQ) else "CHECK_PARTIAL_ZERO"), None, {}, []
    return (*fit(gains), gains)


def analyze(folder):
    data = load(folder)
    preflight(data)
    results, errors, details = [], [], []
    for block in PROBES:
        for mode in MODES[:3]:
            labels = []
            for param in PARAMS:
                label, err, scores, gains = compare(data, block, mode, param)
                labels.append(label)
                errors.append([block, mode, param, label, err, *[scores.get(k) for k in MODELS]])
                for freq, z, gain in zip(FREQ, Z, gains):
                    details.append([block, mode, param, freq, z.real, z.imag, gain.real, gain.imag])
            results.append([block, mode, *labels])
    header = ["case", "mode", *PARAMS]
    write_csv(folder/"summary.csv", header, results)
    write_csv(folder/"residuals.csv", ["case", "mode", "param", "label", "best_err", *MODELS], errors)
    write_csv(folder/"gains.csv", ["case", "mode", "param", "Hz", "z_re", "z_im", "H_re", "H_im"], details)
    for row in [header, *results]:
        print(",".join(row))
    return results


if __name__ == "__main__":
    export_plan(HERE)
