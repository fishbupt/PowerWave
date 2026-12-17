"""PW06 online collection and offline analysis. VISA is imported only by run_sim."""
import csv
import json
import re
import sys
from contextlib import ExitStack
from datetime import datetime
from math import isfinite
from pathlib import Path
from uuid import uuid4

from model import SKEYS, WKEYS, Ten, correct8, correct10, divide, error, inverse_terms, measured, to8
from reference import CASES, DUT, FREQ, network, solt, vector_file as generate_file

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.PW02_04.run import CSET, DEFAULT_ADDRESS, Session, UNITY

TOL = 1e-4
READ_TOL = 1e-6
MODE = "SENS1:CORR:MOD"
BLOCKS = ("BASE", "SOLT", "END")
ORDER = ("TERM10", "TERM8", "TERM8", "TERM10")
NAMES = {
    "df": "Directivity(1,1)", "sf": "SourceMatch(1,1)", "rf": "ReflectionTracking(1,1)",
    "lf": "LoadMatch(2,1)", "tf": "TransmissionTracking(2,1)",
    "dr": "Directivity(2,2)", "sr": "SourceMatch(2,2)", "rr": "ReflectionTracking(2,2)",
    "lr": "LoadMatch(1,2)", "tr": "TransmissionTracking(1,2)",
}
SOLT = tuple(solt(e) for _, e in CASES)


def vector_file():
    # Independent Python versions can round complex division differently.
    raw = (HERE/"tracking.s2p").read_text(encoding="ascii")
    actual, target = raw.splitlines(), generate_file().splitlines()
    if actual[:2] != target[:2] or len(actual) != len(target):
        raise ValueError("tracking.s2p header or length changed")
    for line, ref in zip(actual[2:], target[2:]):
        if error(map(float, line.split()), map(float, ref.split())) > 1e-12:
            raise ValueError("tracking.s2p values changed")
    return raw


def plan(block):
    values = {k: (v,)*len(CASES) for k, v in UNITY.items()}
    if block == "SOLT":
        for k, name in NAMES.items():
            values[name] = tuple(getattr(t, k) for t in SOLT)
    return values


def pair(z):
    return [z.real, z.imag]


def samples(reply):
    data = reply.split(",")
    if len(data) != 2*len(CASES):
        raise ValueError(f"expected {2*len(CASES)} fields, got {len(data)}")
    result = []
    for r, i in zip(data[::2], data[1::2]):
        try:
            v = complex(float(r), float(i))
            result.append(pair(v) if abs(v) < 1e20 else None)
        except ValueError:
            result.append(None)
    return result


class Capture(Session):
    def query(self, command):
        try:
            return super().query(command)
        except Exception:
            print("Query failed:", command, "see local io.txt", flush=True)
            raise

    def setup(self):
        info = super().setup()
        for key in WKEYS[4:]:
            self.send(f"CALC1:PAR:DEF:EXT '{self.token+key}','{key[:2]},2'")
        self.send(f"CALC1:PAR:SEL '{self.token}S11'")
        self.send("SENS1:CORR:WAVE ACT")
        info.update(source=[1, 2], mode=list(ORDER), Hz=FREQ, experiment="PW06")
        return info

    def check_state(self, mode):
        self.own()
        self.require(MODE+"?", (mode,))
        self.require("SENS1:CORR:STAT?", ("1", "ON"))
        self.require("SENS1:CORR:WAVE?", ("ACT",))

    def scan(self, label, mode, expected):
        print(label, mode, "new sweep", flush=True)
        self.send(MODE+" "+mode)
        self.check_state(mode)
        self.send("SENS1:SWE:MODE SING")
        self.require("*OPC?", ("1",))
        self.check_state(mode)
        terms = {}
        for key, target in expected.items():
            read = self.vector(CSET+f'ETERM? "{key}"')
            if error(read, target) > READ_TOL:
                raise ValueError("CalSet changed: " + key)
            terms[key] = list(map(pair, read))
        data = {}
        for key in (*SKEYS, *WKEYS):
            name = key[:-1] if key in WKEYS[:4] else key
            self.send(f"CALC1:PAR:SEL '{self.token+name}'")
            self.require("CALC1:CORR:STAT?", ("1", "ON"))
            self.require(MODE+"?", (mode,))
            for kind in (("RDATA", "SDATA") if key in SKEYS else ("RDATA",)):
                reply = self.query("CALC1:DATA? "+kind)
                self.check()
                data[key+"_"+kind] = samples(reply)
        self.check_state(mode)
        return dict(label=label, mode=mode, terms=terms, data=data)


def collect(dev, folder, token):
    folder.mkdir(parents=True, exist_ok=False)
    print("Output:", folder, flush=True)
    with ExitStack() as stack:
        def output(name):
            return stack.enter_context((folder/name).open("x", encoding="utf-8", newline=""))
        s = Capture(dev, output("io.txt"), token, sys.modules[__name__])
        info = s.setup()
        with output("run.json") as meta:
            json.dump(info, meta, indent=2)
        table = csv.writer(output("terms.csv"))
        table.writerow("block name Hz set_re set_im read_re read_im".split())
        stream = output("scans.jsonl")
        prev = plan("BASE")
        for block in BLOCKS:
            prev = s.configure(prev, block, table)
            for j, mode in enumerate(ORDER if block == "SOLT" else ("TERM10",)):
                scan = s.scan(f"{block}{j}", mode, prev)
                print(json.dumps(scan, allow_nan=False), file=stream, flush=True)
        print(json.dumps({"end": True}), file=stream, flush=True)


def run_sim(address):
    if not re.fullmatch(r"TCPIP0::(?:127\.0\.0\.1|localhost)::hislip\d+::INSTR", address, re.I):
        raise ValueError("Only local simulator HiSLIP addresses are accepted")
    if not str(HERE).isascii():
        raise ValueError("Move PowerWave to an ASCII path before running --sim")
    import pyvisa
    token = "P6"+uuid4().hex[:10].upper()
    folder = HERE/"runs"/(datetime.now().strftime("%Y%m%d_%H%M%S_")+token)
    with ExitStack() as stack:
        rm = pyvisa.ResourceManager()
        stack.callback(rm.close)
        dev = rm.open_resource(address)
        stack.callback(dev.close)
        dev.timeout = 20000
        collect(dev, folder, token)
    return analyze(folder)


def vector(scan, keys, kind, i):
    points = [scan["data"][k+"_"+kind][i] for k in keys]
    if any(p is None for p in points):
        raise ValueError(f"{kind}_invalid")
    v = tuple(complex(*p) for p in points)
    if not all(isfinite(abs(z)) and abs(z) < 1e20 for z in v):
        raise ValueError(f"{kind}_invalid")
    return v


def diagnose(scans, i):
    name, e = CASES[i]
    row = dict(case=name, Hz=FREQ[i])
    base, first, middle, again, last, end = scans
    try:
        raw = [vector(s, SKEYS, "RDATA", i) for s in scans]
        expected = measured(network(e))
        row["raw"] = max(error(v, expected) for v in raw)
        row["unity"] = max(error(vector(s, SKEYS, "SDATA", i), expected) for s in (base, end))
        t = Ten(**{k: complex(*first["terms"][term][i]) for k, term in NAMES.items()})
        gf, gr, _, _, row["r_k"] = inverse_terms(t)
        boxes = to8(t, tol=1e-5)
        row["inv"] = error(e.normalized(), boxes.normalized())
        y10 = vector(first, SKEYS, "SDATA", i)
        y10b = vector(last, SKEYS, "SDATA", i)
        row["S10"] = max(error(y10, DUT), error(y10b, DUT), error(y10, correct10(t, raw[1])))
        # Independent TERM10 readback vs converted 8-term correction with
        # synthesized terminated waves. Never substitute these for TERM8 RDATA.
        m11, m21, m12, m22 = raw[1]
        rebuilt = (1, m11, gf*m21, m21, gr*m12, m12, 1, m22)
        row["rebuilt8"] = error(correct8(boxes, rebuilt), y10)
        row["repeat10"] = error(y10, y10b)
        if max(row[k] for k in ("raw", "unity", "inv", "S10", "repeat10", "rebuilt8")) > TOL:
            return dict(row, status="CONTROL_DEVIATION")
    except ValueError as exc:
        return dict(row, status="CONTROL_INVALID", reason=str(exc))
    row["control"] = "OK"
    try:
        waves = [vector(s, WKEYS, "RDATA", i) for s in (middle, again)]
        row["raw_ratio"] = max(error(measured(w), raw[j]) for j, w in enumerate(waves, 2))
        row.update(gf_cal=gf, gr_cal=gr)
        row["gf_raw"] = divide(waves[0][2], waves[0][3], "b3F")
        row["gr_raw"] = divide(waves[0][4], waves[0][5], "b0R")
        row["switch"] = max(error((divide(w[2], w[3], "b3F"), divide(w[4], w[5], "b0R")),
                                  (gf, gr)) for w in waves)
        y8 = [vector(s, SKEYS, "SDATA", i) for s in (middle, again)]
        row["repeat8"] = error(*y8)
        row["8vs10"] = max(error(y, y10) for y in y8)
        row["S8"] = max(error(y, DUT) for y in y8)
        row["four_wave"] = max(error(y, correct8(boxes, w)) for y, w in zip(y8, waves))
    except ValueError as exc:
        return dict(row, status="INCONCLUSIVE", reason=str(exc))
    if row["raw_ratio"] > TOL or row["repeat8"] > TOL:
        return dict(row, status="INCONCLUSIVE", reason="RAW_RATIO_OR_REPEAT")
    if row["switch"] > TOL:
        return dict(row, status="INCONCLUSIVE", reason="SWITCH_DIFFERENT")
    if max(row["8vs10"], row["S8"], row["four_wave"]) > TOL:
        return dict(row, status="DEVIATION", reason="TERM8")
    return dict(row, status="FIT")


def load_run(folder):
    info = json.loads((folder/"run.json").read_text(encoding="utf-8"))
    if info["experiment"] != "PW06" or info["Hz"] != list(FREQ):
        raise ValueError("wrong experiment or frequencies")
    scans = [json.loads(line) for line in (folder/"scans.jsonl").read_text(encoding="utf-8").splitlines()]
    order = [("BASE0", "TERM10"), *((f"SOLT{j}", m) for j, m in enumerate(ORDER)), ("END0", "TERM10")]
    if not scans or scans.pop() != {"end": True} or [(s["label"], s["mode"]) for s in scans] != order:
        raise ValueError("INCOMPLETE: expected six completed sweeps in order")
    for s in scans:
        for key, target in plan(s["label"][:-1]).items():
            if error((complex(*a) for a in s["terms"][key]), target) > READ_TOL:
                raise ValueError("CalSet readback mismatch "+key)
    return info, scans


def analyze(folder):
    info, scans = load_run(folder)
    rows = [diagnose(scans, i) for i in range(len(CASES))]
    with (folder/"comparison.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)
    keys = "raw unity inv S10 rebuilt8 switch S8 four_wave 8vs10".split()
    lines = [f"PW06 {info['origin']} {info['firmware']} {info['calset']} tol={TOL:g}",
             "case status "+" ".join(keys)+" reason"]
    for r in rows:
        lines.append(" ".join([r["case"], r["status"], *(
            f"{r[k]:.3g}" if k in r else "NA" for k in keys), r.get("reason", "-")]))
    result = "PASS" if all(r["status"] == "FIT" for r in rows) else (
        "DEVIATION" if any("DEVIATION" in r["status"] for r in rows) else "INCONCLUSIVE")
    lines.append(f"TERM10 + reconstructed 8-term controls: {sum(r.get('control')=='OK' for r in rows)}/{len(rows)}")
    lines.append("SIM "+result)
    report = "\n".join(lines)+"\n"
    (folder/"report.txt").write_text(report, encoding="utf-8")
    print(report, end="")
    return result
