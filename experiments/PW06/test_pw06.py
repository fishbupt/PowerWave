"""Synthetic protocol checks. No hardware and no import of PyVISA."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path

import diagnose
from model import Boxes, WKEYS, SKEYS, correct8, error, measured, to8, to10
from offline import verify
from reference import CASES, JOINT, DUT, network, solt, vector_file
from simulator import CSET, MODE, UNITY, collect, analyze, run_sim, vector_file as checked_file


class Fake:
    """Answers use the independent nodal reference, not the conversion under test."""
    def __init__(self, fault=""):
        self.fault = fault
        self.mode = "TERM10"
        self.on = False
        self.terms = {k: [v]*len(CASES) for k, v in UNITY.items()}
        self.sweeps = []
        self.token = ""
        self.names = {}
        self.ready = False

    def write(self, cmd):
        key, _, arg = cmd.partition(" ")
        if key == MODE:
            self.mode = "TERM10" if self.fault == "locked" else arg
            self.ready = False
        elif key == "SENS1:CORR:STAT":
            self.on = arg == "ON"
        elif key == "SENS1:SWE:MODE" and arg == "SING":
            self.sweeps.append(self.mode)
        elif key == "CALC1:PAR:DEF:EXT":
            name, param = arg.split("'")[1::2]
            self.names[name] = param.replace(",1", "F").replace(",2", "R")
        elif key == "CALC1:PAR:SEL":
            self.key = self.names[arg.strip("'")]
        elif key == CSET+"CRE:DEF":
            self.token = arg.split("'")[1]
        elif key == CSET+"ETERM":
            _, name, text = arg.split('"')
            seq = [float(x) for x in text[1:].split(",")]
            self.terms[name] = [complex(*p) for p in zip(seq[::2], seq[1::2])]

    def query(self, cmd):
        if cmd == "*OPC?":
            self.ready = True
        replies = {"*IDN?": "Keysight,N5247B,TEST,FAKE", "SYST:ERR?": "0,no error",
                   "SYST:SIM:DUT:NOIS:STAT?": "0", "SENS1:CORR:STAT?": str(int(self.on)),
                   "*OPC?": "1", CSET+"NAME?": self.token, CSET+"ETER:CAT?": ",".join(UNITY),
                   MODE+"?": self.mode, "SENS1:CORR:WAVE?": "ACT", "CALC1:CORR:STAT?": "1"}
        if cmd in replies:
            return replies[cmd]
        if cmd.startswith(CSET+"ETERM?"):
            values = self.terms[cmd.split('"')[1]]
        elif cmd.startswith("CALC1:DATA?"):
            if not self.ready or not self.sweeps or self.sweeps[-1] != self.mode:
                raise AssertionError("query without new sweep")
            values = []
            for i, (_, e) in enumerate(CASES):
                waves = network(e)
                if self.key in SKEYS:
                    s = measured(waves)
                    if cmd.endswith("SDATA") and len(self.sweeps) in (2, 3, 4, 5):
                        s = DUT
                        if self.mode == "TERM8" and i == 1:
                            if self.fault == "bad_point":
                                s = (9.91e37, *s[1:])
                            if self.fault == "wrong_s":
                                s = (.123j, *s[1:])
                    values.append(s[SKEYS.index(self.key)])
                else:
                    if self.mode == "TERM8" and self.fault == "switch" and i == 1:
                        waves = (*waves[:2], .3*waves[3], *waves[3:])
                    values.append(waves[WKEYS.index(self.key)])
        else:
            raise AssertionError(cmd)
        return ",".join(f"{v.real:.9g},{v.imag:.9g}" for v in values)


class TestPW06(unittest.TestCase):
    def test_reference(self):
        self.assertIn("OFFLINE PASS", verify(100))
        self.assertEqual(len(checked_file().splitlines()), len(vector_file().splitlines()))

    def test_known(self):
        self.assertEqual(to10(Boxes()).tf, 1)
        self.assertAlmostEqual(to10(Boxes(gr=.15j)).lr, .15j)
        self.assertAlmostEqual(to10(Boxes(gf=.22)).lf, .22)
        self.assertLess(error(correct8(to8(solt(JOINT)), network(JOINT)), DUT), 1e-12)

    def test_degenerate(self):
        with self.assertRaises(ValueError):
            to8(replace(solt(JOINT), tr=0))
        with self.assertRaises(ValueError):
            to10(Boxes(e33=1, gf=1))
        with self.assertRaises(ValueError):
            to8(replace(solt(JOINT), lf=float("nan")))
        with self.assertRaises(ValueError):
            correct8(JOINT, network(JOINT)[:4]*2)

    def test_remote_refused(self):
        with self.assertRaises(ValueError):
            run_sim("TCPIP0::example.com::hislip0::INSTR")

    def capture(self, fault):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)/"data"
        sim = Fake(fault)
        with redirect_stdout(io.StringIO()):
            collect(sim, folder, "P6FAKE")
        self.assertEqual(sim.sweeps, ["TERM10"]*2+["TERM8"]*2+["TERM10"]*2)
        self.assertEqual(sim.terms, {k: [v]*len(CASES) for k, v in UNITY.items()})
        return folder

    def test_complete(self):
        folder = self.capture("")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(analyze(folder), "PASS")
            self.assertEqual(analyze(folder), "PASS")
        p = folder/"scans.jsonl"
        scans = p.read_text().splitlines()
        p.write_text("\n".join(scans[:-1]))
        with self.assertRaises(ValueError):
            analyze(folder)
        msg = json.loads(scans[2])
        msg["terms"]["LoadMatch(2,1)"][0] = [0.2, 0]
        scans[2] = json.dumps(msg)
        p.write_text("\n".join(scans))
        with self.assertRaises(ValueError):
            analyze(folder)

    def test_reference_hypothesis(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(diagnose.check_summary(), (11, 5, 6))
            folder = self.capture("")
            self.assertEqual(diagnose.report(folder), (0, 0, 11))
            p = folder/"scans.jsonl"
            scans = [json.loads(line) for line in p.read_text().splitlines()]
            for scan in scans[2:4]:
                data = scan["data"]
                for i, (_, e) in enumerate(CASES):
                    for key in ("a2F_RDATA", "a1R_RDATA"):
                        data[key][i] = [1., 0.]
                    waves = tuple(complex(*data[k+"_RDATA"][i]) for k in WKEYS)
                    if diagnose.separation(e, waves) < 1e-8:
                        data["S11_SDATA"][i] = None
                    else:
                        for key, z in zip(SKEYS, correct8(e, waves), strict=True):
                            data[key+"_SDATA"][i] = [z.real, z.imag]
            p.write_text("\n".join(map(json.dumps, scans)))
            before = p.read_bytes()
            self.assertEqual(diagnose.report(folder), (11, 6, 5))
            self.assertEqual(p.read_bytes(), before)
            self.assertEqual(analyze(folder), "INCONCLUSIVE")

    def test_diag_rejects_bad_data(self):
        with redirect_stdout(io.StringIO()):
            for fault in ("wrong_s", "bad_point", "switch"):
                folder = self.capture(fault)
                self.assertEqual(diagnose.report(folder)[2], 10)

    def test_locked(self):
        with self.assertRaisesRegex(RuntimeError, "TERM8"):
            self.capture("locked")

    def test_isolated_faults(self):
        for fault, result, reason in [("switch", "INCONCLUSIVE", "SWITCH_DIFFERENT"),
                                     ("bad_point", "INCONCLUSIVE", "SDATA_invalid"),
                                     ("wrong_s", "DEVIATION", "TERM8")]:
            with self.subTest(fault=fault), redirect_stdout(io.StringIO()):
                folder = self.capture(fault)
                self.assertEqual(analyze(folder), result)
                report = (folder/"report.txt").read_text()
                self.assertIn(reason, report)
                self.assertEqual(report.count(" FIT "), len(CASES)-1)


if __name__ == "__main__":
    unittest.main()
