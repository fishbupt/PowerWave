"""Independent float32 SCPI fixture and model discrimination checks. No VISA."""
from cmath import exp
from contextlib import redirect_stdout
import csv
from io import StringIO
from pathlib import Path
import struct
import sys
import tempfile
import unittest

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.PW02_04.run import acquire, CSET
from experiments.PW05 import model as m


def float32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def solve_incident(a, b, c, d, u, v):
    # Independent elimination of the first unknown in a 2x2 system.
    y = (v-c*u/a)/(d-c*b/a)
    return (u-b*y)/a, y


def reference(e, variant):
    # Estimate S via row elimination from independently driven port states.
    x, y, z, w = .25+.125j, .5-.25j, .125j, -.125+.1j
    v1 = (x-e[m.D])/e[m.R]
    v2 = y/e[m.T]
    v3 = z/e[m.TR]
    v4 = (w-e[m.DR])/e[m.RR]
    a, b = 1+e[m.ES]*v1, e[m.EL]*v2
    c, d = e[m.LR]*v3, 1+e[m.SR]*v4
    s11, s12 = solve_incident(a,b,c,d,v1,v3)
    s21, s22 = solve_incident(a,b,c,d,v2,v4)
    sp = dict(S11=s11, S12=s12, S21=s21, S22=s22)
    g = e[m.G]
    # Solve the loaded network using S and the two boundary conditions.
    inc, ret = solve_incident(1-e[m.ES]*s11, -e[m.ES]*s12,
                              -e[m.EL]*s21, 1-e[m.EL]*s22, 1/g, 0)
    refl, out = s11*inc+s12*ret, s21*inc+s22*ret
    if variant == "late":
        refl = (x/e[m.R]-e[m.D])/g
        inc = 1/g+e[m.ES]*refl
    if variant == "local":
        refl, out = (x-e[m.D])/e[m.KB], y/e[m.KT]
        inc, ret = 1/g+e[m.ES]*refl, e[m.EL]*out
    act = dict(a1=inc, b1=refl, a2=ret, b2=out)
    mat = dict(a1=inc, b1=refl-s12*ret, a2=0, b2=out-s22*ret)
    return sp, act, mat


class Instrument:
    """Simulate a raw S2P and a chosen correction hypothesis, with a fresh phase per sweep."""
    def __init__(self, variant="product"):
        self.variant = variant
        self.enabled = False
        self.sweeps = 0
        self.terms = {k:[v]*11 for k,v in m.UNITY.items()}
        self.name = None
        self.commands = []

    def write(self, cmd):
        self.commands.append(cmd)
        if cmd.startswith(CSET+"CRE:DEF"):
            self.name = cmd.split("'")[1]
        elif cmd.startswith(CSET+"ETERM "):
            _, name, pairs = cmd.split('"')
            nums = [float32(float(x)) for x in pairs[1:].split(",")]
            self.terms[name] = [complex(*nums[j:j+2]) for j in range(0,len(nums),2)]
        elif cmd.startswith("CALC1:PAR:SEL"):
            self.p = cmd.split("'")[1][len("P5TEST"):]
        elif cmd.startswith("SENS1:CORR:STAT "):
            self.enabled = cmd.endswith(" ON")
        elif cmd.startswith("SENS1:CORR:WAVE "):
            self.mode = cmd.split()[-1]
        elif cmd.endswith("MODE SING"):
            self.sweeps += 1

    def reading(self, i, corrected):
        phase = .316227766*exp(1j*(.31*self.sweeps+.07*i))
        e = {k:v[i] for k,v in self.terms.items()}
        raw = dict(a1=phase, b1=phase*(.25+.125j), a2=phase, b2=phase*(.5-.25j))
        if not corrected:
            return {**m.S, **raw}[self.p]
        sp, act, mat = reference(e, self.variant)
        if self.p in sp:
            return sp[self.p]
        if self.mode == "RESP":
            return raw[self.p]/e[f"ResponseTracking({self.p})"]
        return phase*(act if self.mode=="ACT" else mat)[self.p]

    def query(self, cmd):
        def encode(values):
            return ",".join(str(float32(x)) for z in values for x in (z.real,z.imag))
        if cmd.startswith(CSET+"ETERM?"):
            return encode(self.terms[cmd.split('"')[1]])
        if cmd.startswith("CALC1:DATA?"):
            return encode(self.reading(i,cmd.endswith("SDATA")) for i in range(11))
        if cmd == CSET+"NAME?":
            return self.name
        if cmd == "SENS1:CORR:WAVE?":
            return self.mode
        return {"*IDN?":"Offline,N5247B,MOCK,TEST", "SYST:ERR?":'+0,"No error"',
                "SYST:SIM:DUT:NOIS:STAT?":"0", "*OPC?":"+1", CSET+"ETER:CAT?":",".join(self.terms),
                "SENS1:CORR:STAT?":str(int(self.enabled)), "SENS1:CORR:MOD?":"TERM10"}[cmd]


class PW05Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.dev = Instrument()
        cls.path = cls.root/"product"
        with redirect_stdout(StringIO()):
            cls.results = acquire(cls.dev, cls.path, "P5TEST", m)

    def table(self, path):
        with path.open(encoding="utf-8-sig",newline="") as f:
            return list(csv.DictReader(f))

    def test_collect_and_replay(self):
        self.assertEqual(self.dev.sweeps,44)
        self.assertTrue(all(set(v)=={m.UNITY[k]} for k,v in self.dev.terms.items()))
        self.assertEqual(len(self.table(self.path/"samples.csv")), 3872)
        self.assertEqual(len(self.table(self.path/"terms.csv")), 1936)
        with redirect_stdout(StringIO()):
            self.assertEqual(self.results, m.analyze(self.path))
        self.assertEqual([r["status"] for r in self.results], ["CONSISTENT"]*11)
        fits = [r["ACT_model"] for r in self.table(self.path/"candidates.csv") if r["result"]=="FIT"]
        self.assertEqual(fits, ["PRODUCT"])

    def test_cancellation(self):
        raw = dict(a1=1, b1=.25+.125j, b2=.5-.25j, a2=1)
        y = m.actual(raw,m.setting("CANCEL", 0))
        self.assertEqual(y["a1"], .5)
        self.assertEqual(y["b1"], raw["b1"])
        self.assertEqual(y["b2"], -.5j*raw["b2"])

    def test_alternatives(self):
        for variant, expected in [("late","D_AFTER_R"), ("local","RX_LOCAL")]:
            with self.subTest(variant=variant), redirect_stdout(StringIO()):
                path = self.root/variant
                rows = acquire(Instrument(variant),path,"P5TEST",m)
                self.assertIn("DEVIATION", [r["status"] for r in rows])
                self.assertEqual([r["ACT_model"] for r in self.table(path/"candidates.csv")
                                  if r["result"]=="FIT"], [expected])

    def test_rx_swap_reverse_and_local_match(self):
        data, terms = m.load(self.path)
        freq = m.FREQ[0]
        for mode in ("ACT", "MATC"):
            waves = {}
            for b in ("JOINT", "RX_SWAP", "REVERSE"):
                raw, y = m.unpack(data[b,freq,mode])
                waves[b] = m.normalized(raw,y)
            self.assertLess(m.worst(waves["JOINT"], waves["RX_SWAP"]),1e-5)
            if mode == "ACT":
                self.assertLess(m.worst(waves["JOINT"], waves["REVERSE"]),1e-5)
            else:
                self.assertGreater(m.worst(waves["JOINT"], waves["REVERSE"]),1e-4)
        group = data["JOINT",freq,"MATC"]
        group["b2"] = (group["b2"][0], 0j)
        _, err, _, _ = m.examine(data,"JOINT",freq,terms["JOINT",freq])
        self.assertGreater(err["MATC_local"], .01)
        self.assertLess(err["ACT"],m.TOL)

    def test_input_integrity(self):
        for name in ("samples.csv","terms.csv"):
            for fault in ("missing","duplicate","nan"):
                folder = self.root/(name+fault)
                folder.mkdir()
                for file in ("samples.csv","terms.csv"):
                    lines = (self.path/file).read_bytes().splitlines(keepends=True)
                    if name == file:
                        if fault == "missing":
                            lines.pop()
                        elif fault == "duplicate":
                            lines.append(lines[-1])
                        else:
                            lines[-1] = lines[-1].rsplit(b",",1)[0]+b",nan\n"
                    (folder/file).write_bytes(b"".join(lines))
                with self.assertRaises(ValueError):
                    m.load(folder)

    def test_unstable_control(self):
        traces, e = m.load(self.path)
        f = m.FREQ[5]
        group = traces["TRACK",f,"ACT2"]
        raw, y = group["b2"]
        group["b2"] = raw, y*1.1
        self.assertIn("REPEAT",m.examine(traces,"TRACK",f,e["TRACK",f])[3])

    def test_readback_fault(self):
        dev = Instrument()
        dev.terms[m.ES][3] = .1
        with self.assertRaisesRegex(ValueError,"CalSet readback"), redirect_stdout(StringIO()):
            acquire(dev,self.root/"invalid","P5TEST",m)
        self.assertEqual(dev.sweeps,0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
