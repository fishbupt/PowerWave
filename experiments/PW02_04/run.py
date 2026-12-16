"""Acquire the PW02–04 series on an N5247B simulator or replay an existing run."""
import argparse
import csv
from contextlib import ExitStack
from datetime import datetime
import json
from math import isfinite
from pathlib import Path
from uuid import uuid4

if __package__:
    from . import model
else:
    import model

# Both experiment suites use the same CH1 sweep, parameter order and 16 TERM10 terms.
FREQ, MODES, PARAMS, UNITY = model.FREQ, model.MODES, model.PARAMS, model.UNITY

CSET = "SENS1:CORR:CSET:"
DEFAULT_ADDRESS = "TCPIP0::127.0.0.1::hislip0::INSTR"


class Session:
    def __init__(self, device, log, token, experiment=model):
        self.experiment = experiment
        self.device = device
        self.log = log
        self.token = token

    def query(self, command):
        print(">", command, file=self.log, flush=True)
        result = self.device.query(command).strip()
        print("<", result, file=self.log, flush=True)
        return result.strip('"').strip("'")

    def check(self):
        err = self.query("SYST:ERR?")
        if int(err.split(",")[0]):
            raise RuntimeError(f"{err} (see local io.txt)")

    def send(self, command):
        print(">", command, file=self.log, flush=True)
        self.device.write(command)
        self.check()

    def require(self, command, choices):
        answer = self.query(command).upper().lstrip("+")
        self.check()
        if answer not in choices:
            raise RuntimeError(f"{command} returned {answer}, expected {choices}")
        return answer

    def own(self):
        self.require(CSET+"NAME?", (self.token,))

    def vector(self, command):
        answer = self.query(command)
        self.check()
        a = [float(x) for x in answer.split(",")]
        if len(a) != 2*len(FREQ) or any(not isfinite(x) or abs(x) > 1e20 for x in a):
            raise ValueError("Invalid data for "+command)
        return tuple(complex(*a[i:i+2]) for i in range(0, len(a), 2))

    def setup(self):
        path = self.experiment.HERE/"tracking.s2p"
        if path.read_text(encoding="ascii") != self.experiment.vector_file():
            raise ValueError("tracking.s2p differs from the experiment definition")
        parts = self.query("*IDN?").split(",")
        self.check()
        if len(parts) < 4 or parts[1].strip().upper() != "N5247B":
            raise RuntimeError("Expected the N5247B simulator")
        # Simulator-only query must succeed before any writes.
        self.require("SYST:SIM:DUT:NOIS:STAT?", ("0", "1", "ON", "OFF"))
        self.require("SENS1:CORR:STAT?", ("0", "OFF"))
        for cmd in ("FORM:DATA ASC", "SENS1:SWE:MODE HOLD", "SENS1:SWE:TYPE LIN",
                    "SENS1:FREQ:STAR 1E9", "SENS1:FREQ:STOP 2E9", "SENS1:SWE:POIN 11",
                    "SOUR1:POW -10", "SENS1:AVER OFF", "SENS1:CORR:MOD TERM10",
                    "SYST:SIM:DUT:NOIS:STAT OFF", f'SYST:SIM:DUT:FILE "{path}"'):
            self.send(cmd)
        self.require("*OPC?", ("1",))
        self.require("SYST:SIM:DUT:NOIS:STAT?", ("0", "OFF"))
        for p in PARAMS:
            measurement = p if p.startswith("S") else p+",1"
            self.send(f"CALC1:PAR:DEF:EXT '{self.token+p}','{measurement}'")
        self.send(f"CALC1:PAR:SEL '{self.token}S11'")
        self.send(CSET+f"CRE:DEF '{self.token}','Full 2P+(1,2)'")
        self.own()
        self.send("SENS1:CORR:STAT ON")
        catalog = self.query(CSET+"ETER:CAT?")
        self.check()
        missing = [term for term in UNITY if term not in catalog]
        if missing:
            raise ValueError(f"Missing CalSet terms: {missing}")
        return {"model": parts[1], "firmware": parts[3], "channel": 1, "source": 1,
                "mode": "TERM10", "nominal_dBm": -10, "calset": self.token,
                "origin": "N5247B Simulator", "blocks": list(self.experiment.BLOCKS)}

    def configure(self, previous, block, writer):
        expected = self.experiment.plan(block)
        changed = [k for k in UNITY if previous[k] != expected[k]]
        # Restore terms that return to unity before writing new perturbations.
        changed.sort(key=lambda k: expected[k] != (UNITY[k],)*len(FREQ))
        for key in changed:
            self.own()
            pairs = ",".join(f"{z.real},{z.imag}" for z in expected[key])
            self.send(CSET+f'ETERM "{key}",'+pairs)
        if changed:
            self.own()
            self.send(CSET+"SAVE")
            self.send("SENS1:CORR:STAT OFF")
            self.send("SENS1:CORR:STAT ON")
            self.require("*OPC?", ("1",))
        self.own()
        mismatches = []
        for term, values in expected.items():
            actual = self.vector(CSET+f'ETERM? "{term}"')
            for freq, target, read in zip(FREQ, values, actual, strict=True):
                writer.writerow([block, term, freq, target.real, target.imag, read.real, read.imag])
                if abs(read-target) > 1e-6:
                    mismatches.append((term, freq, target, read))
        if mismatches:
            raise ValueError(f"{block}: CalSet readback changed. First mismatch: {mismatches[0]}")
        return expected

    def capture(self, block, mode, writer):
        self.own()
        requested = "ACT" if mode == "ACT2" else mode
        self.send("SENS1:CORR:WAVE "+requested)
        self.require("SENS1:CORR:WAVE?", (requested,))
        self.require("SENS1:CORR:STAT?", ("1", "ON"))
        self.require("SENS1:CORR:MOD?", ("TERM10",))
        self.send("SENS1:SWE:MODE SING")
        self.require("*OPC?", ("1",))
        for param in PARAMS:
            self.send(f"CALC1:PAR:SEL '{self.token+param}'")
            corrected = self.vector("CALC1:DATA? SDATA")
            raw = self.vector("CALC1:DATA? RDATA")
            for f, r, y in zip(FREQ, raw, corrected, strict=True):
                writer.writerow([block, mode, param, f, r.real, r.imag, y.real, y.imag])


def acquire(device, folder, token, experiment=model):
    folder.mkdir(parents=True, exist_ok=False)
    print("Output:", folder, flush=True)
    with ExitStack() as stack:
        log = stack.enter_context((folder/"io.txt").open("w", encoding="utf-8"))
        session = Session(device, log, token, experiment)
        info = session.setup()
        (folder/"run.json").write_text(json.dumps(info, indent=2)+"\n", encoding="utf-8")
        def table(name, header):
            file = stack.enter_context((folder/name).open("w", newline="", encoding="utf-8-sig"))
            writer = csv.writer(file)
            writer.writerow(header.split())
            return file, writer
        tf, terms = table("terms.csv", "case term Hz set_re set_im read_re read_im")
        sf, samples = table("samples.csv", "case mode param Hz raw_re raw_im corrected_re corrected_im")
        previous = experiment.plan("BASE")
        for block in experiment.BLOCKS:
            print("Recording", block, flush=True)
            previous = session.configure(previous, block, terms)
            tf.flush()
            for mode in MODES:
                session.capture(block, mode, samples)
                sf.flush()
    return experiment.analyze(folder)


def run_sim(address, experiment=model):
    import pyvisa
    token = "PT"+uuid4().hex[:10].upper()
    folder = experiment.HERE/"runs"/(datetime.now().strftime("%Y%m%d_%H%M%S_")+token)
    with ExitStack() as stack:
        rm = pyvisa.ResourceManager()
        stack.callback(rm.close)
        dev = rm.open_resource(address)
        stack.callback(dev.close)
        dev.timeout = 20000
        return acquire(dev, folder, token, experiment)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--sim", action="store_true", help="Use a fresh N5247B simulator CH1")
    actions.add_argument("--replay", type=Path, help="Offline run directory")
    parser.add_argument("--visa", default=DEFAULT_ADDRESS)
    args = parser.parse_args()
    if args.sim:
        run_sim(args.visa)
    else:
        model.analyze(args.replay)
