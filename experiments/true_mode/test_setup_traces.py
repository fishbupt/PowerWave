"""Offline SCPI flow checks. The fake does not establish firmware support."""
import io
import re
from contextlib import redirect_stdout
from unittest import TestCase, main
from unittest.mock import patch

import setup_traces as ui


class FakeVNA:
    def __init__(self):
        self.idn = "Keysight Technologies,N5247B,TEST,A.20.95.05"
        self.writes = []
        self.names = ["CH1_S11_1"]
        self.markers = {}
        self.terms = {}
        self.state = {"SENS1:CORR:STAT": "0", "SYST:SIM:DUT:NOIS:STAT": "1",
                      "CALC1:PAR:CAT:EXT": "CH1_S11_1,S11", "DISP:CAT": "1",
                      "CALC1:EQU:VAL": "1", "*OPC": "+1"}
        self.cal = ""
        self.sel = ""
        self.sim = True
        self.error = 0

    def write(self, cmd):
        self.writes.append(cmd)
        key, _, rest = cmd.partition(" ")
        self.state[key] = rest
        if key == ui.CS + "CRE:DEF":
            self.cal = rest.split("'")[1]
        elif key == ui.CS + "ETERM":
            term, values = rest.split('",')
            self.terms[term[1:]] = values
        elif key == "CALC1:PAR:DEF:EXT":
            self.names.append(rest.split("'")[1])
        elif key == "CALC1:PAR:SEL":
            self.sel = rest.strip("'")
            assert self.sel in self.names
        elif key == "CALC1:PAR:DEL":
            self.names.remove(rest.strip("'"))
        elif key.startswith("CALC1:MARK"):
            self.markers.setdefault(self.sel, {})[key] = rest

    def query(self, cmd):
        if cmd == "SYST:ERR?":
            code, self.error = self.error, 0
            return f'{code},"test"'
        if cmd == "*IDN?":
            return self.idn
        if cmd == "SYST:SIM:DUT:NOIS:STAT?" and not self.sim:
            self.error = -113
            return "0"
        if cmd == "SOUR1:CAT?":
            return '"Port 1,Port 2,Port 3,Port 4,Bal Port 1,Bal Port 2"'
        if cmd.startswith("SOUR1:POW? "):
            return "-6.9897"
        if cmd == ui.CS + "NAME?":
            return self.cal
        if cmd == ui.CS + "ETER:CAT?":
            return ",".join(ui.settings())
        if cmd.startswith(ui.CS + "ETERM?"):
            return self.terms[cmd.split('"')[1]]
        if cmd == "CALC1:PAR:MNUM?":
            return str(1 + self.names.index(self.sel))
        if cmd == "CALC1:DATA? SDATA":
            tm = self.state[ui.TM] == "ON"
            key = self.sel[-2:]
            v = ({"B1": .45, "D1": -.45, "B3": .45, "D3": .45} if tm else
                 {"B1": .45, "D1": 0, "B3": 0, "D3": .45})[key]
            return ",".join([f"{v},0"] * 5)
        if cmd == "CALC1:DATA? FDATA":
            v = 0 if self.state[ui.TM] == "OFF" else (-1 if self.sel.endswith("Q1") else 1)
            return ",".join([str(v)] * 5)
        return self.state[cmd.removesuffix("?")]


class TestPanel(TestCase):
    def setUp(self):
        log = io.StringIO()
        log.name = "test.log"
        self.dev = FakeVNA()
        self.panel = ui.Panel(self.dev, log)
        out = redirect_stdout(io.StringIO())
        self.output = out.__enter__()
        self.addCleanup(out.__exit__, None, None, None)

    def test_setup_and_toggle(self):
        self.panel.setup()
        with patch("builtins.input", side_effect=["t", "m", "r", "a", "", "s", "q"]):
            self.panel.interact()
        sent = self.dev.writes
        self.assertEqual(sum("CRE:DEF" in c for c in sent), 1)
        self.assertEqual(sum("CSET:ETERM " in c for c in sent), 9)
        self.assertEqual(self.dev.state[ui.TM], "OFF")
        self.assertEqual(self.dev.state["SENS1:SWE:MODE"], "CONT")
        self.assertIn('CALC1:EQU:TEXT "Tr4/Tr3"', sent)
        self.assertIn('CALC1:EQU:TEXT "Tr5/Tr6"', sent)
        self.assertEqual(self.panel.eq, {"Q1", "Q3inv"})
        self.assertIn('SOUR1:POW -6.9897,"Bal Port 1"', sent)
        self.assertNotIn("不符", self.output.getvalue())
        self.assertNotIn("未通过", self.output.getvalue())
        doc = (ui.HERE.parents[1] / "true_mode_readme.md").read_text("utf-8")
        for term, pairs in self.dev.terms.items():
            self.assertIn(f'ETERM "{term}",{pairs}', doc)
        self.assertEqual(len(re.findall("TRAC[12]:FEED", "\n".join(sent))), 7)

    def test_markers_on_both_equation_traces(self):
        self.panel.setup()
        for key, mid in (("Q1", 7), ("Q3inv", 8)):
            with self.subTest(trace=mid):
                self.assertEqual(self.panel.ids[key], mid)
                markers = self.dev.markers.get(self.panel.names[key], {})
                for n, hz in enumerate((1250000000, 1500000000, 1750000000), 1):
                    self.assertEqual(markers.get(f"CALC1:MARK{n}:STAT"), "ON")
                    self.assertEqual(markers.get(f"CALC1:MARK{n}:X"), str(hz))

    def test_trace8_title_error_does_not_skip_markers(self):
        write = self.dev.write

        def reject_title(cmd):
            write(cmd)
            if cmd.startswith("DISP:MEAS8:TITL:DATA "):
                self.dev.error = -113

        with patch.object(self.dev, "write", side_effect=reject_title):
            self.panel.setup()
        markers = self.dev.markers.get(self.panel.names["Q3inv"], {})
        self.assertEqual(markers.get("CALC1:MARK3:X"), "1750000000")

    def test_equation_fallback(self):
        self.dev.state["CALC1:EQU:VAL"] = "0"
        self.panel.setup()
        self.assertFalse(self.panel.eq)
        self.assertEqual(len(self.dev.names), 6)
        self.assertIn("D1/B1", self.output.getvalue())

    def test_wrong_model_real_instrument_or_used_session(self):
        for field in ("model", "hardware", "cal", "display"):
            self.set_fake(field)
            with self.assertRaises(RuntimeError):
                self.panel.setup()
            self.assertEqual(self.dev.writes, [])

    def set_fake(self, field):
        self.dev = self.panel.dev = FakeVNA()
        if field == "model":
            self.dev.idn = "Keysight,N5242B,DEMO,A"
        if field == "hardware":
            self.dev.sim = False
        if field == "cal":
            self.dev.state["SENS1:CORR:STAT"] = "1"
        if field == "display":
            self.dev.state["DISP:CAT"] = "1,2"

    def test_calset_change_or_drift(self):
        self.panel.setup()
        token = self.dev.cal
        self.dev.cal = "OTHER"
        with self.assertRaises(RuntimeError):
            self.panel.capture("t")
        self.dev.cal = token
        self.dev.terms["SourceMatch(1,1)"] = "0,0,0,0,0,0,0,0,0,0"
        with self.assertRaises(RuntimeError):
            self.panel.capture()

    def test_complex_ratios_and_invalid_points(self):
        got = ui.ratios({"B1": [1j, 0], "D1": [2, 1], "B3": [0, .3j], "D3": [1j, .6]})
        self.assertEqual(got, {"Q1": [-2j, None], "Q3inv": [0, .5j]})
        with self.assertRaises(ValueError):
            ui.vector("0,1,nan,2,0,0,0,0,0,0")


if __name__ == "__main__":
    main()
