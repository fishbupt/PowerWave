"""Synthetic offline fixtures for the capture protocol and analysis gates."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
from unittest import TestCase, main
from zipfile import ZipFile
from unittest.mock import Mock, patch

import analyze
import diagnose
import auto_verify as run
import setup_traces as ui
from test_setup_traces import FakeVNA


class Simulator(FakeVNA):
    def __init__(self, fault=""):
        super().__init__()
        self.fault = fault
        self.state[run.MODEL] = "TERM10"
        self.state[ui.TM] = "OFF"
        self.singles = 0

    def write(self, cmd):
        if self.fault == "locked" and cmd == run.MODEL+" TERM10" and self.state[ui.TM] == "ON":
            self.error = -221
            return
        super().write(cmd)
        if cmd == run.SWEEP+"SING":
            self.singles += 1
            if self.singles == 9 and self.fault == "sweep":
                self.state[run.MODEL] = "TERM8"
        if cmd == ui.TM+" ON" and self.fault == "locked":
            self.state[run.MODEL] = "TERM8"
        if self.fault == "layout" and cmd == ui.BAL+"DEV BBAL":
            self.state[run.MODEL] = "TERM8"
        if self.fault == "cont" and cmd == run.SWEEP+"CONT":
            self.state[run.MODEL] = "TERM8"
        if self.fault == "abort" and self.singles == 4 and cmd == ui.BAL+"DEV BBAL":
            self.error = -221

    def query(self, cmd):
        if cmd in ("SOUR1:POW1?", "SOUR1:POW3?"):
            return "-10"
        if cmd == "CALC1:CORR:STAT?":
            return "1"
        if cmd not in ("CALC1:DATA? SDATA", "CALC1:DATA? RDATA", "CALC1:DATA? FDATA"):
            return super().query(cmd)
        raw = "RDATA" in cmd
        tm = self.state[ui.TM] == "ON" and self.fault != "single"
        wave = self.state["SENS1:CORR:WAVE"]
        k = self.sel[12:] if self.sel.startswith("TM") else (
            "S11" if ui.BAL+"DEV" not in self.state else "SDD21")
        if self.fault == "no_mixed_raw" and raw and k in ("SDD21", "SCC21"):
            # No response means the VISA query blocks before SYST:ERR? can run.
            self.error = 105
            raise TimeoutError(f"{k} RDATA unavailable")
        if self.fault == "point" and tm and not raw and k == "SDD21":
            return "0.45,0,0.315,0,9.91E37,0,0.315,0,0.315,0"
        s = {"S11": [0,0,0,0,.5], "S22": [0,.4,.4,.4,0], "S21": [.45]*5, "S43": [.45]*5,
             "S23": [0]+[.18]*4, "S41": [0]+[.09]*4, "SDD21": [.45]+[.315]*4,
             "SCC21": [.45]+[.585]*4}
        u, v = ((1, -1) if tm else (1, 0)) if k.endswith("1") else ((1, 1) if tm else (0, 1))
        b = [.45*u] + [.45*u+.18*v]*4
        d = [.45*v] + [.09*u+.45*v]*4
        if wave != "MATC" or raw or (self.fault == "load" and tm):
            b[2] /= .9
        if wave == "RESP" and not raw:
            b[3] /= 2
        if raw and self.fault == "power" and tm and wave == "MATC":
            b[2] *= 1.2
            d[2] *= 1.2
        if k in ui.RATIOS:
            p, q = (d,b) if k == "Q1" else (b,d)
            if self.fault == "display":
                return "0,0,0,0,0"
            return ",".join(str(x/y) for x,y in zip(p,q))
        result = s[k] if k in s else (b if k.startswith("B") else d)
        return ",".join(f"{x},0" for x in result)


class TestAuto(TestCase):
    def test_wait_message_does_not_send_visa_commands(self):
        device = Mock()
        runner = run.Auto(device, StringIO(), StringIO())
        runner.pending = (100., "SE RESP", "*OPC?")
        stop = Mock()
        stop.wait.side_effect = [False, False, False, False, True]
        with redirect_stdout(StringIO()) as out, patch("auto_verify.time.monotonic", side_effect=[104,105,106,115]):
            runner.watch(stop)
        self.assertEqual(out.getvalue().count("*OPC?"), 2)
        self.assertIn("[SE RESP] 已等待 5 秒", out.getvalue())
        self.assertFalse(device.mock_calls)

    def test_timeout_after_layout(self):
        device = Mock()
        device.query.side_effect = TimeoutError
        events = StringIO()
        runner = run.Auto(device, StringIO(), events)
        runner.stage = "LAYOUT"
        with redirect_stdout(StringIO()) as out, self.assertRaises(TimeoutError):
            runner.progress("显示")
            runner.scpi("DISP:ARR TILE")
        self.assertIn("SYST:ERR? (after DISP:ARR TILE)", out.getvalue())
        self.assertIn("TimeoutError", json.loads(events.getvalue())["message"])
        self.assertIsNone(runner.pending)
        device.query.assert_called_once_with("SYST:ERR?")

    def run_case(self, fault=""):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"run"
        self.vna = Simulator(fault)
        with redirect_stdout(StringIO()), patch("auto_verify.time.sleep"):
            run.acquire(self.vna, self.path)
        self.events = [json.loads(x) for x in (self.path/"events.jsonl").read_text().splitlines()]
        self.scans = [s for s in self.events if s["event"] == "scan"]
        return (self.path/"report.txt").read_text()

    def test_nominal_and_replay(self):
        report = self.run_case()
        self.assertIn("CONTROLS_OK", report)
        self.assertNotIn("DEVIATION", report)
        self.assertIn("F1=-1.33333[FIT]", report)
        self.assertIn("F2=1.11111[FIT]", report)
        self.assertIn("F3=2[FIT]", report)
        self.assertIn("source-only error=0.306667", report)
        self.assertEqual(len(self.scans), 16)
        self.assertEqual(sum("CRE:DEF" in c for c in self.vna.writes), 1)
        self.assertEqual(len((self.path/"observations.csv").read_text().splitlines()), 161)
        self.assertEqual(self.vna.state["SENS1:SWE:MODE"], "HOLD")
        with ZipFile(self.path/"share.zip") as z:
            self.assertNotIn("io.txt", z.namelist())
            self.assertNotIn(str(ui.DUT), z.read("events.jsonl").decode())
        with redirect_stdout(StringIO()):
            analyze.report(self.path)
        self.assertEqual(report, (self.path/"report.txt").read_text())

    def test_forced_eight_not_mixed(self):
        report = self.run_case("locked")
        self.assertIn("TERM10_REJECTED", report)
        self.assertIn("TERM8_OBS_ONLY", report)
        self.assertIn("INCONCLUSIVE", report)
        self.assertNotIn("CONTROLS_OK", report)
        self.assertNotIn(run.MODEL+" TERM8", self.vna.writes)
        self.assertEqual(len(self.scans), 28)

    def test_mixed_mode_without_raw_data(self):
        report = self.run_case("no_mixed_raw")
        self.assertIn("CONTROLS_OK", report)
        self.assertEqual(len(self.scans), 16)
        for scan in self.scans:
            traces = scan["traces"]
            for name in run.SINGLE if scan["stage"] == "STD" else run.MIXED:
                self.assertEqual(len(traces[name]["SDATA"]), 5)
                self.assertEqual("RDATA" in traces[name], scan["stage"] == "STD")
            for name in ui.RECEIVERS:
                for kind in ("SDATA", "RDATA"):
                    self.assertEqual(len(traces[name][kind]), 5)

    def test_model_change_during_sweep(self):
        report = self.run_case("sweep")
        self.assertIn("MODEL_CHANGED", report)
        self.assertEqual(self.scans[9]["attempt"], 2)
        self.assertIn("SE10/TM10/BACK10 ACT comparison: CONTROLS_OK", report)

    def test_transitions(self):
        for fault, action in [("layout", "DEV BBAL"), ("cont", "MODE CONT")]:
            with self.subTest(fault=fault):
                report = self.run_case(fault)
                self.assertIn(action+" TERM10 -> TERM8", report)

    def test_nonideal_data(self):
        for fault, expected in [("single", "F0_MAPPING"), ("load", "DEVIATION"),
                                ("power", "RAW_CHANGED_OR_MISSING")]:
            with self.subTest(fault=fault):
                self.assertIn(expected, self.run_case(fault))

    def test_display_independent(self):
        report = self.run_case("display")
        self.assertIn("DISPLAY_MISMATCH", report)
        self.assertIn("F1=-1.33333[FIT]", report)

    def test_point_diagnostics(self):
        report = self.run_case("point")
        self.assertIn("INCONCLUSIVE", report)
        output = StringIO()
        folder = diagnose.locate(self.vna.cal, self.path.parent)
        with redirect_stdout(output):
            diagnose.diagnose(folder)
        self.assertIn("TM ACT#1 SDD21 SDATA invalid=F2(1.5GHz)", output.getvalue())
        self.assertIn("RDATA F0=(-1,1) F1=(-1.33333,1.16667) DM_CM_LIKE", output.getvalue())
        self.assertIn("SDATA F0=(0,0) F1=(0.2,0.4) SE_LIKE", output.getvalue())
        self.assertEqual(report, (folder/"report.txt").read_text())
        io = folder/"io.txt"
        io.write_text(io.read_text(encoding="utf-8").replace("9.91E37", "NaN"), encoding="utf-8")
        self.assertIn("F2(1.5GHz)", diagnose.invalid_details(io, self.scans, self.vna.cal)[0])
        io.write_text("", encoding="utf-8")
        self.assertIn("mismatch", diagnose.invalid_details(io, self.scans, self.vna.cal)[0])
        io.unlink()
        self.assertIn("missing", diagnose.invalid_details(io, self.scans, self.vna.cal)[0])

    def test_display_diagnostics(self):
        self.run_case("display")
        with redirect_stdout(StringIO()) as output:
            diagnose.diagnose(self.path)
        self.assertIn("TM MATC Q1 F0 q=-1 display=0 denominator=0.45", output.getvalue())

    def test_partial_results(self):
        with self.assertRaises(ui.Rejected):
            self.run_case("abort")
        self.assertIn("INCOMPLETE", (self.path/"report.txt").read_text())
        self.assertTrue((self.path/"share.zip").exists())


if __name__ == "__main__":
    main()
