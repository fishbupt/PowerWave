"""Offline checks with a simulated SCPI transport. No Keysight readings generated."""
from cmath import exp
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from model import FREQ, S, UNITY, Z, fit, load, compare, analyze
from run import acquire, CSET


class FakeDevice:
    def __init__(self, source_only=False):
        self.source_only = source_only
        self.terms = {k: [v]*len(FREQ) for k,v in UNITY.items()}
        self.sweep = 0
        self.writes = []
        self.enabled = False

    def write(self, cmd):
        self.writes.append(cmd)
        if cmd.startswith(CSET+"CRE:DEF"):
            self.name = cmd.split("'")[1]
        elif cmd.startswith(CSET+"ETERM "):
            _, key, pairs = cmd.split('"')
            a = list(map(float, pairs[1:].split(",")))
            self.terms[key] = [complex(x,y) for x,y in zip(a[::2], a[1::2], strict=True)]
        elif cmd.startswith("CALC1:PAR:SEL"):
            self.param = cmd.split("'")[1][-2:]
            if self.param.startswith("1") or self.param.startswith("2"):
                self.param = "S"+self.param
        elif cmd.startswith("SENS1:CORR:WAVE "):
            self.mode = cmd.split()[-1]
        elif cmd.startswith("SENS1:CORR:STAT "):
            self.enabled = cmd.endswith(" ON")
        elif cmd.endswith("MODE SING"):
            self.sweep += 1

    def value(self, i, corrected):
        p = self.param
        rt = lambda w: self.terms[f"ResponseTracking({w})"][i]
        er = self.terms["ReflectionTracking(1,1)"][i]
        et = self.terms["TransmissionTracking(2,1)"][i]
        if p in S:
            return S[p] / ({"S11": er, "S21": et}.get(p, 1) if corrected else 1)
        raw = .316 * exp(.07j*self.sweep) * {"a1":1, "b1":S["S11"], "a2":1, "b2":S["S21"]}[p]
        if not corrected:
            return raw
        if self.mode == "RESP":
            return raw/rt(p)
        if p == "a2":
            return 0
        if self.source_only:
            return raw/rt("a1")/{"b1": er, "b2": et}.get(p, 1)
        return raw/rt(p)

    def query(self, cmd):
        def encode(values):
            return ",".join(str(x) for z in values for x in (z.real, z.imag))
        if cmd.startswith(CSET+"ETERM?"):
            return encode(self.terms[cmd.split('"')[1]])
        if cmd.startswith("CALC1:DATA?"):
            return encode(self.value(i, cmd.endswith("SDATA")) for i in range(len(FREQ)))
        if cmd == CSET+"NAME?":
            return self.name
        if cmd == "SENS1:CORR:WAVE?":
            return self.mode
        return {"*IDN?": "Mock,N5247B,DUMMY,TEST", "SYST:ERR?": '+0,"No error"',
                "SYST:SIM:DUT:NOIS:STAT?":"0", "*OPC?":"+1", CSET+"ETER:CAT?":",".join(self.terms),
                "SENS1:CORR:STAT?":str(int(self.enabled)), "SENS1:CORR:MOD?":"TERM10"}[cmd]


class TestTracking(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"synthetic"

    def capture(self, device):
        with redirect_stdout(StringIO()):
            return acquire(device, self.path, "PTTEST")

    def test_signatures(self):
        expected = {"ONE": [1]*11, "MUL":Z, "DIV":[1/z for z in Z],
                    "CONJ_MUL":[z.conjugate() for z in Z],
                    "CONJ_DIV":[1/z.conjugate() for z in Z],
                    "MAG_MUL":[abs(z) for z in Z], "MAG_DIV":[1/abs(z) for z in Z]}
        for name, values in expected.items():
            self.assertEqual(fit(values)[0], name)
        self.assertEqual(fit([2]*11)[0], "OTHER")

    def test_two_hypotheses(self):
        for source in (True, False):
            with self.subTest(source=source):
                dev = FakeDevice(source)
                rows = self.capture(dev)
                self.assertEqual(len(rows), 18)
                self.assertEqual(dev.sweep, 32)
                self.assertTrue(all(all(x==UNITY[k] for x in v) for k,v in dev.terms.items()))
                def waves(block, mode):
                    return next(r[6:] for r in rows if r[:2]==[block,mode])
                self.assertEqual(waves("PW02_b1","RESP"), ["ONE","DIV","ONE","ONE"])
                self.assertEqual(waves("PW02_a1","ACT"),
                                 ["DIV","DIV","ZERO","DIV"] if source else ["DIV","ONE","ZERO","ONE"])
                self.assertEqual(waves("PW02_b1","ACT")[1], "ONE" if source else "DIV")
                self.assertEqual(waves("PW03","ACT")[1], "DIV" if source else "ONE")
                self.assertEqual(waves("PW04","ACT")[3], "DIV" if source else "ONE")
                with redirect_stdout(StringIO()):
                    self.assertEqual(rows,analyze(self.path))
                self.path = self.path.with_name("other")

    def test_readback_coupling(self):
        class Coupled(FakeDevice):
            def write(self, cmd):
                super().write(cmd)
                if cmd.startswith(CSET+'ETERM "ResponseTracking(a1)"'):
                    self.terms["ResponseTracking(b1)"][1] = 2
        with self.assertRaisesRegex(ValueError, "CalSet readback changed"):
            self.capture(Coupled())

    def test_refuse_unknown_instrument(self):
        class Other(FakeDevice):
            def query(self, cmd):
                return "Unknown" if cmd == "SYST:SIM:DUT:NOIS:STAT?" else super().query(cmd)
        dev = Other()
        with self.assertRaises(RuntimeError):
            self.capture(dev)
        self.assertFalse(dev.writes)

    def test_bad_data(self):
        self.capture(FakeDevice())
        data = load(self.path)
        for mode,block,marker in [("ACT2","PW03","ACT_REPEAT"),("ACT","END","END_DRIFT")]:
            key = block,mode,"b1",FREQ[3]
            r,y = data[key]
            changed = {**data, key:(r,2*y)}
            self.assertIn(marker,compare(changed,"PW03","ACT","b1")[0])
        path = self.path/"samples.csv"
        path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:-1]))
        with self.assertRaisesRegex(ValueError, "Missing reading"):
            load(self.path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
