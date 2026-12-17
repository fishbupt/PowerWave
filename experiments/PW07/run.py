"""PW07: classify raw reference receiver levels and phases on N5247B Simulator."""
import argparse
import cmath
import csv
import json
import math
import re
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
DUT = HERE.parent / "PW06" / "tracking.s2p"
DEFAULT = "TCPIP0::127.0.0.1::hislip0::INSTR"
FREQ = tuple(range(1_000_000_000, 2_000_000_001, 100_000_000))
PLAN = (
    ("BASE", -10, -10), ("A", -10, -20), ("B", -20, -10),
    ("C", -10, -30), ("D", -30, -10), ("E", -10, 0),
    ("F", 0, -10), ("END", -10, -10),
)
# One-based receiver and active source port. RDATA only, no CalSet.
WAVES = {"a1,1": (1, 1), "a2,1": (2, 1), "a1,2": (1, 2), "a2,2": (2, 2)}
PARAMS = (*WAVES, "S21", "S12")
DB_TOL, DEG_TOL, S_TOL, SET_TOL = .01, .01, 1e-4, .001
REPEATS = (1, 2)


def dut_check():
    lines = DUT.read_text(encoding="ascii").splitlines()
    if lines[1] != "# Hz S RI R 50":
        raise ValueError("Expected original PW06 tracking.s2p (Hz S RI)")
    result = {"S21": [], "S12": []}
    for hz, line in zip(FREQ, lines[2:], strict=True):
        row = list(map(float, line.split()))
        if len(row) != 9 or row[0] != hz or not all(map(math.isfinite, row)):
            raise ValueError("Invalid PW06 S2P input")
        result["S21"].append(complex(*row[3:5]))
        result["S12"].append(complex(*row[5:7]))
    return result


def parse(reply):
    items = reply.split(",")
    if len(items) != 2*len(FREQ):
        raise ValueError(f"Expected {2*len(FREQ)} RDATA fields, received {len(items)}")
    out = []
    for r, i in zip(items[::2], items[1::2]):
        try:
            v = complex(float(r), float(i))
            out.append([v.real, v.imag] if abs(v) < 1e20 else None)
        except ValueError:
            out.append(None)
    return out


def validate_power(got, wanted):
    if len(got) != 2 or not all(math.isfinite(v) and abs(v-w) <= SET_TOL
                                for v, w in zip(got, wanted, strict=True)):
        raise ValueError(f"Power readback {got}, requested {wanted}")


class Session:
    def __init__(self, device, log):
        self.dev, self.log = device, log
        self.token = "P7"+uuid4().hex[:10].upper()

    def io(self, cmd):
        print(">", cmd, file=self.log, flush=True)
        try:
            if "?" in cmd.split()[0]:
                response = self.dev.query(cmd).strip()
                if cmd != "*IDN?":
                    print("<", response, file=self.log, flush=True)
                return response.strip("\"'")
            self.dev.write(cmd)
        except Exception as exc:
            raise RuntimeError(f"{cmd}: {exc}") from exc

    def scpi(self, cmd, allowed=()):
        result = self.io(cmd)
        err = self.io("SYST:ERR?")
        if int(err.split(",")[0]) != 0:
            raise RuntimeError(f"{cmd}: {err}")
        if allowed and result.upper().lstrip("+") not in allowed:
            raise RuntimeError(f"{cmd} returned {result}, expected {allowed}")
        return result

    def setup(self):
        dut_check()
        if not str(DUT).isascii():
            raise ValueError("Use an ASCII path for the simulator DUT.")
        ident = self.scpi("*IDN?").split(",")
        if len(ident) < 4 or ident[1].strip().upper() != "N5247B":
            raise RuntimeError("Expected N5247B Simulator")
        self.scpi("SYST:SIM:DUT:NOIS:STAT?", ("0", "1", "ON", "OFF"))
        self.scpi("SENS1:CORR:STAT?", ("0", "OFF"))
        cat = self.scpi("CALC1:PAR:CAT:EXT?").split(",")
        if len(cat) != 2 or cat[1].strip().upper() != "S11":
            raise RuntimeError("Start with a fresh CH1 containing only the default S11.")
        print("N5247B", ident[3], self.token, flush=True)
        for cmd in ("FORM:DATA ASC", "SENS1:SWE:MODE HOLD", "SENS1:SWE:TYPE LIN",
                    "SENS1:FREQ:STAR 1E9", "SENS1:FREQ:STOP 2E9", "SENS1:SWE:POIN 11",
                    "SENS1:AVER OFF", "SYST:SIM:DUT:NOIS:STAT OFF",
                    f'SYST:SIM:DUT:FILE "{DUT}"', "SOUR1:POW:COUP OFF"):
            self.scpi(cmd)
        self.scpi("*OPC?", ("1",))
        self.names = {}
        for ix, param in enumerate(PARAMS):
            name = self.token + "M" + str(ix)
            self.names[param] = name
            self.scpi(f"CALC1:PAR:DEF:EXT '{name}','{param}'")
        return dict(experiment="PW07", simulator="N5247B", firmware=ident[3].strip(),
                    token=self.token, Hz=FREQ, channel=1, correction=False, coupled=False,
                    model=self.scpi("SENS1:CORR:MOD?"), dummy="PW06/tracking.s2p")

    def state(self, wanted):
        for cmd in ("SOUR1:POW:COUP?", "SENS1:CORR:STAT?", "SYST:SIM:DUT:NOIS:STAT?"):
            self.scpi(cmd, ("0", "OFF"))
        powers = [float(self.scpi(f"SOUR1:POW{i}?")) for i in (1, 2)]
        validate_power(powers, wanted)
        return powers

    def sweep(self, case, p1, p2, rep):
        print(f"{case} #{rep}  P1={p1} P2={p2} dBm", flush=True)
        if rep == 1:
            self.scpi(f"SOUR1:POW1 {p1}")
            self.scpi(f"SOUR1:POW2 {p2}")
            self.scpi("*OPC?", ("1",))
        before = self.state([p1, p2])
        self.scpi("SENS1:SWE:MODE SING")
        self.scpi("*OPC?", ("1",))
        data = {}
        for param, name in self.names.items():
            self.scpi(f"CALC1:PAR:SEL '{name}'")
            data[param] = parse(self.scpi("CALC1:DATA? RDATA"))
        after = self.state([p1, p2])
        return dict(case=case, rep=rep, before=before, after=after, data=data)


def collect(dev, folder):
    folder.mkdir(parents=True, exist_ok=False)
    print("Output:", folder, flush=True)
    with (folder/"io.txt").open("x", encoding="utf-8") as log, \
         (folder/"scans.jsonl").open("x", encoding="utf-8") as stream:
        s = Session(dev, log)
        info = s.setup()
        (folder/"run.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
        for case, p1, p2 in PLAN:
            for rep in REPEATS:
                scan = s.sweep(case, p1, p2, rep)
                print(json.dumps(scan, allow_nan=False), file=stream, flush=True)
        print('{"end":true}', file=stream, flush=True)


def run_sim(address):
    if not re.fullmatch(r"TCPIP0::(?:127\.0\.0\.1|localhost)::hislip\d+::INSTR", address, re.I):
        raise ValueError("Only localhost simulator HiSLIP is accepted.")
    import pyvisa
    folder = HERE/"runs"/(datetime.now().strftime("%Y%m%d_%H%M%S_")+uuid4().hex[:6])
    with ExitStack() as stack:
        rm = pyvisa.ResourceManager()
        stack.callback(rm.close)
        dev = rm.open_resource(address)
        stack.callback(dev.close)
        dev.timeout = 20000
        collect(dev, folder)
    return analyze(folder)


def load_run(folder):
    info = json.loads((folder/"run.json").read_text(encoding="utf-8"))
    if info["experiment"] != "PW07" or info["Hz"] != list(FREQ) or info["coupled"] or info["correction"]:
        raise ValueError("Expected PW07 uncoupled, uncorrected data")
    scans = [json.loads(line) for line in (folder/"scans.jsonl").read_text(encoding="utf-8").splitlines()]
    order = [(name, rep) for name, _, _ in PLAN for rep in REPEATS]
    if not scans or scans.pop() != {"end": True} or [(s["case"], s["rep"]) for s in scans] != order:
        raise ValueError("INCOMPLETE: expected 16 ordered scans and end record")
    targets = {k: [p1, p2] for k, p1, p2 in PLAN}
    for s in scans:
        for when in ("before", "after"):
            validate_power(s[when], targets[s["case"]])
        for key in PARAMS:
            if len(s["data"][key]) != len(FREQ):
                raise ValueError("Incomplete trace "+key)
    return info, scans


def number(pair):
    if pair is None:
        return None
    v = complex(*pair)
    return v if abs(v) < 1e20 else None


def rows(scans):
    controls = dut_check()
    for scan in scans:
        data, p = scan["data"], scan["after"]
        for i, hz in enumerate(FREQ):
            s_err = max(abs(v-controls[key][i]) if (v := number(data[key][i])) is not None
                        else math.inf for key in controls)
            for name, (receiver, source) in WAVES.items():
                z = number(data[name][i])
                usable = z is not None and abs(z) > 1e-12
                level = 20*math.log10(abs(z)) if usable else None
                yield dict(case=scan["case"], rep=scan["rep"], Hz=hz, P1=p[0], P2=p[1],
                           wave=name, re=z.real if z is not None else None,
                           im=z.imag if z is not None else None, dBm=level,
                           phase_deg=math.degrees(cmath.phase(z)) if usable else None,
                           rx_err_dB=abs(level-p[receiver-1]) if usable else None,
                           src_err_dB=abs(level-p[source-1]) if usable else None,
                           S_err=s_err)


def fmt(n):
    return "NA" if n is None else f"{n:.6g}"


def summary(info, records):
    title = f"PW07 {info['simulator']} {info['firmware']} {info['token']} RDATA CH1"
    lines = [title, "First sweep at 1 GHz: measured dBm/phase_deg",
             "case P1 P2   a1,1   a2,1   a1,2   a2,2"]
    for name, _, _ in PLAN:
        sample = [r for r in records if r["case"] == name and r["rep"] == 1 and r["Hz"] == FREQ[0]]
        lines.append(f"{name} {sample[0]['P1']:g} {sample[0]['P2']:g}   " +
                     "   ".join(fmt(r["dBm"])+"/"+fmt(r["phase_deg"]) for r in sample))
    valid = [r for r in records if r["dBm"] is not None]
    s_err = max(r["S_err"] for r in records)
    lines += [f"valid={len(valid)}/{len(records)} S21/S12 max_err={s_err:.4g}",
              "Max errors, all sweeps: wave rx_dB src_dB abs_phase_deg"]
    for name in WAVES:
        group = [r for r in valid if r["wave"] == name]
        lines.append(name+"  "+"  ".join(fmt(max((abs(r[k]) for r in group), default=None))
                                         for k in ("rx_err_dB", "src_err_dB", "phase_deg")))
    if len(valid) != len(records) or s_err > S_TOL:
        return "\n".join(lines+["INCONCLUSIVE: invalid/zero reference or DUT control failed"])+"\n", 2
    # Diagonal references follow the same prediction under both hypotheses.
    diag = [r for r in valid if r["wave"] in ("a1,1", "a2,2")]
    off = [r for r in valid if r["wave"] in ("a2,1", "a1,2") and r["P1"] != r["P2"]]
    rx = max(r["rx_err_dB"] for r in off)
    src = max(r["src_err_dB"] for r in off)
    if max(r["rx_err_dB"] for r in diag) > DB_TOL:
        amp = "ACTIVE_REFERENCE_MISMATCH"
    elif max(r["rx_err_dB"] for r in valid) <= DB_TOL and src > DB_TOL:
        amp = "RECEIVER_PORT"
    elif max(r["src_err_dB"] for r in valid) <= DB_TOL and rx > DB_TOL:
        amp = "SOURCE_PORT"
    else:
        amp = "OTHER"
    worst = max(valid, key=lambda r: abs(r["phase_deg"]))
    phase = "ZERO" if abs(worst["phase_deg"]) <= DEG_TOL else "NONZERO"
    lines += [f"Off-source unequal powers n={len(off)} rx_max_dB={rx:.6g} src_max_dB={src:.6g}",
              f"AMPLITUDE={amp} tol={DB_TOL} dB",
              f"PHASE={phase} tol={DEG_TOL} deg max_abs={abs(worst['phase_deg']):.6g} deg"]
    if phase == "NONZERO":
        lines.append(f"Worst phase: {worst['case']} #{worst['rep']} {worst['wave']} {worst['Hz']} Hz")
    return "\n".join(lines)+"\n", 0


def analyze(folder):
    info, scans = load_run(folder)
    records = list(rows(scans))
    with (folder/"samples.csv").open("w", encoding="utf-8-sig", newline="") as f:
        table = csv.DictWriter(f, list(records[0]))
        table.writeheader()
        table.writerows(records)
    report, code = summary(info, records)
    (folder/"report.txt").write_text(report, encoding="utf-8")
    print(report, end="")
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--sim", action="store_true")
    action.add_argument("--replay", type=Path, metavar="RUN_DIR")
    action.add_argument("--plan", action="store_true")
    parser.add_argument("--visa", default=DEFAULT)
    args = parser.parse_args()
    if args.plan:
        dut_check()
        print("PW07 predictions only: a1,1 a2,1 a1,2 a2,2 (dBm)")
        for name, p1, p2 in PLAN:
            print(name, "RECEIVER_PORT", (p1,p2,p1,p2), "SOURCE_PORT", (p1,p1,p2,p2))
        return 0
    if args.replay:
        return analyze(args.replay)
    return run_sim(args.visa)


if __name__ == "__main__":
    raise SystemExit(main())
