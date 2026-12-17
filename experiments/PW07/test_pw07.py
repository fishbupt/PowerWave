"""Synthetic transport and analysis tests, not simulator observations."""
import cmath
import io
import math
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest

import run


class Fake:
    def __init__(self, rule="receiver", phase=0):
        self.rule = rule
        self.phase = phase
        self.writes = []
        self.coupled = True
        self.power = {}
        self.names = {}
        self.sweeps = 0
        self.ready = False
        self.controls = run.dut_check()

    def write(self, cmd):
        self.writes.append(cmd)
        op, _, arg = cmd.partition(" ")
        if op == "SOUR1:POW:COUP":
            self.coupled = arg != "OFF"
        if op in ("SOUR1:POW1", "SOUR1:POW2"):
            assert not self.coupled
            self.power[int(op[-1])] = float(arg)
        if op == "CALC1:PAR:DEF:EXT":
            name, param = arg.split("'")[1::2]
            self.names[name] = param
        if op == "CALC1:PAR:SEL":
            self.selected = self.names[arg.strip("'")]
        if cmd == "SENS1:SWE:MODE SING":
            self.sweeps += 1
            self.ready = False

    def query(self, cmd):
        if cmd == "*OPC?":
            self.ready = True
        if cmd in ("SOUR1:POW1?", "SOUR1:POW2?"):
            return "5" if self.rule == "bad_power" else str(self.power[int(cmd[-2])])
        if cmd == "CALC1:DATA? RDATA":
            assert self.sweeps and self.ready
            name = self.selected
            if name in self.controls:
                data = list(self.controls[name])
                if self.rule == "wrong_dut":
                    data[-1] = 0
            else:
                receiver, source = map(int, name[1:].split(","))
                port = receiver if self.rule != "source" else source
                z = cmath.rect(10**(self.power[port]/20), math.radians(self.phase))
                data = [z]*11
                if name == "a2,1" and self.sweeps == 4:
                    if self.rule == "bad_wave":
                        data[-1] = 9.91e37
                    if self.rule == "one_phase":
                        data[-1] *= -1j
                    if self.rule == "other":
                        data[-1] *= .5
            return ",".join(f"{z.real:.10g},{z.imag:.10g}" for z in data)
        return {"*IDN?": "Keysight,N5247B,SECRET,FAKE", "SYST:ERR?": "+0,no error",
                "SYST:SIM:DUT:NOIS:STAT?": "0", "SENS1:CORR:STAT?": "0",
                "CALC1:PAR:CAT:EXT?": '"CH1_S11_1,S11"', "SENS1:CORR:MOD?": "TERM10",
                "*OPC?": "+1", "SOUR1:POW:COUP?": str(int(self.coupled))}[cmd]


class TestPW07(unittest.TestCase):
    def capture(self, rule, phase=0):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/"out"
        dev = Fake(rule, phase)
        with redirect_stdout(io.StringIO()):
            run.collect(dev, self.folder)
            status = run.analyze(self.folder)
        self.assertEqual(dev.sweeps, 16)
        self.assertFalse(any("CSET" in cmd for cmd in dev.writes))
        self.assertEqual(len((self.folder/"samples.csv").read_text(encoding="utf-8-sig").splitlines()), 705)
        self.assertNotIn("SECRET", (self.folder/"io.txt").read_text(encoding="utf-8"))
        return status, (self.folder/"report.txt").read_text(encoding="utf-8")

    def test_own_port_and_replay(self):
        code, report = self.capture("receiver")
        self.assertEqual(code, 0)
        self.assertIn("AMPLITUDE=RECEIVER_PORT", report)
        self.assertIn("PHASE=ZERO", report)
        self.assertIn("unequal powers n=264", report)
        with redirect_stdout(io.StringIO()) as out:
            run.analyze(self.folder)
        self.assertEqual(report, out.getvalue())

    def test_common_nonzero_phase(self):
        _, report = self.capture("source", 30)
        self.assertIn("AMPLITUDE=SOURCE_PORT", report)
        self.assertIn("PHASE=NONZERO", report)
        self.assertIn("max_abs=30", report)

    def test_one_phase_on_repeat(self):
        _, report = self.capture("one_phase")
        self.assertIn("A #2 a2,1 2000000000 Hz", report)

    def test_other(self):
        self.assertIn("AMPLITUDE=OTHER", self.capture("other")[1])

    def test_unusable(self):
        for rule in ("wrong_dut", "bad_wave"):
            code, report = self.capture(rule)
            self.assertEqual(code, 2)
            self.assertIn("INCONCLUSIVE", report)

    def test_missing_sweep(self):
        self.capture("receiver")
        p = self.folder/"scans.jsonl"
        p.write_text("\n".join(p.read_text(encoding="utf-8").splitlines()[1:]), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "INCOMPLETE"):
            run.analyze(self.folder)

    def test_readback(self):
        with self.assertRaisesRegex(ValueError, "Power readback"):
            self.capture("bad_power")

    def test_remote_refused(self):
        with self.assertRaises(ValueError):
            run.run_sim("TCPIP0::example.com::hislip0::INSTR")


if __name__ == "__main__":
    unittest.main()
