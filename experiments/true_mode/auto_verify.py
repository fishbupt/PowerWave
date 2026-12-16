# /// script
# requires-python = ">=3.10"
# dependencies = ["pyvisa>=1.13"]
# ///
"""Unattended N5247B simulator capture. The model is an observation, not a constant."""
import argparse
from contextlib import ExitStack
from datetime import datetime
import json
from pathlib import Path
import sys
from threading import Event, Thread
import time
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

import setup_traces as ui
import analyze

SINGLE = ("S11", "S21", "S23", "S41", "S43", "S22")
MIXED = ("SDD21", "SCC21")
PLAN = ("RESP", "ACT", "MATC", "ACT2")
MODEL = "SENS1:CORR:MOD"
SWEEP = "SENS1:SWE:MODE "
WAVE = "SENS1:CORR:WAVE "


class Auto(ui.Panel):
    def __init__(self, device, log, stream):
        super().__init__(device, log)
        self.stream = stream
        self.stage = "START"
        self.last = None
        self.watching = False
        self.observed8 = False
        self.pending = None
        self.previous = ""
        self.context = "START"

    def progress(self, step):
        self.context = f"{self.stage} {step}"
        print(f"[{self.context}]", flush=True)

    def io(self, cmd):
        # The watchdog only reads this snapshot. Only the main thread touches VISA.
        action = cmd if cmd != "SYST:ERR?" else f"{cmd} (after {self.previous})"
        self.pending = (time.monotonic(), self.context, action)
        try:
            return super().io(cmd)
        except Exception as exc:
            print(f"[{self.context}] {action}  {type(exc).__name__}", flush=True)
            self.save("notice", message=f"{self.context} {action.split()[0]} {type(exc).__name__}")
            raise
        finally:
            self.pending = None
            if cmd != "SYST:ERR?":
                self.previous = cmd

    def watch(self, stop):
        last = None
        while not stop.wait(1):
            current = self.pending
            if current is None:
                continue
            start, context, action = current
            elapsed = int(time.monotonic() - start)
            tick = (start, elapsed // 15)
            if elapsed >= 5 and tick != last:
                print(f"[{context}] 已等待 {elapsed} 秒  {action}", flush=True)
                last = tick

    def save(self, kind, **values):
        print(json.dumps(dict(event=kind, stage=self.stage, **values),
                         ensure_ascii=False, allow_nan=False), file=self.stream, flush=True)

    def probe(self, action):
        model = self.model()
        if self.last != model:
            print(f"  {self.stage}  {action}  {self.last or '-'} -> {model}")
        self.save("model", action=action, model=model)
        self.last = model
        return model

    def scpi(self, cmd):
        result = super().scpi(cmd)
        if self.watching and (cmd == "*OPC?" or ("?" not in cmd and cmd.startswith(
                (MODEL, "SENS1:CORR:STAT ", ui.CS+"CRE:", ui.CS+"SAVE", ui.BAL,
                 SWEEP, WAVE, "CALC1:PAR:DEF", "CALC1:EQU:STAT", "SOUR1:POW")))):
            self.probe(cmd)
        return result

    def preflight(self):
        super().preflight()
        self.save("start", firmware=self.firmware, calset=self.token, freq_GHz=ui.FREQ,
                  model_name="N5247B", channel=1, requested="TERM10")
        self.watching = True
        self.probe("initial")

    def state(self, standard):
        if standard:
            self.select("S11")
            self.verify_cal()
            tm = [False, False]
            mapping = []
        else:
            self.select("SDD21")
            mapping = [int(x) for x in self.scpi(ui.BAL+"TOP:BBAL:PPOR?").split(",")]
            tm = [self.expect(ui.BAL+f"BPOR{n}:STIM:TRU:STAT?", "1", "0", "ON", "OFF")
                  in ("1", "ON") for n in (1, 2)]
            self.verify_cal()
        return dict(model=self.model(), wave=self.scpi("SENS1:CORR:WAVE?").upper(),
                    true_ports=tm, ports=mapping, calset=self.token, correction=True)

    def signals(self, standard):
        values, flags = {}, []
        context = self.context
        for key in (*(SINGLE if standard else MIXED), *ui.RECEIVERS):
            self.context = f"{context} {key}"
            self.select(key)
            trace = values[key] = {"model": self.probe("select " + key)}
            trace["corrected"] = self.scpi("CALC1:CORR:STAT?").lstrip("+").upper()
            if trace["corrected"] not in ("1", "ON"):
                flags.append(key + "_CORR_OFF")
            # The N5247B simulator can report +105 without a query response for
            # mixed-mode RDATA. Only corrected S is needed for these controls.
            kinds = ("SDATA",) if key in MIXED else ("SDATA", "RDATA")
            for kind in kinds:
                try:
                    v = ui.vector(self.scpi("CALC1:DATA? " + kind))
                    trace[kind] = [[x.real, x.imag] for x in v]
                except (ui.Rejected, ValueError):
                    trace[kind] = None
                    flags.append(key + "_" + kind + "_INVALID")
        for key in sorted(self.eq):
            self.context = f"{context} {key}"
            self.select(key)
            try:
                v = [float(x) for x in self.scpi("CALC1:DATA? FDATA").split(",")]
                if len(v) != 5 or not all(abs(x) < 1e20 for x in v):
                    raise ValueError("invalid FDATA")
                values[key] = {"FDATA": v}
                n, d = ui.RATIOS[key]
                if values[n]["SDATA"] and values[d]["SDATA"]:
                    q = [analyze.div(complex(*x), complex(*y))
                         for x, y in zip(values[n]["SDATA"], values[d]["SDATA"])]
                    if any(z is None or abs(z.real-x) > analyze.TOL for x, z in zip(v, q)):
                        flags.append(key + "_DISPLAY_MISMATCH")
            except (ui.Rejected, ValueError):
                flags.append(key + "_DISPLAY_INVALID")
        self.context = context
        return values, flags

    def block(self, name, true_mode=False, retry10=False):
        self.stage = name
        self.progress("准备激励和校准状态")
        standard = name == "STD"
        self.scpi(SWEEP + "HOLD")
        self.expect("*OPC?", "1")
        self.expect(ui.CS+"NAME?", self.token)
        if not standard:
            self.stimulus(true_mode)
        if retry10:
            self.probe("before TERM10 retry")
            try:
                self.scpi(MODEL+" TERM10")
            except ui.Rejected:
                self.save("notice", message="TERM10_REJECTED")
            self.probe("after TERM10 retry")
        power = {}
        if not true_mode:
            power = {str(port): float(self.scpi(f"SOUR1:POW{port}?")) for port in (1, 3)}
            if any(abs(v+10) > .05 for v in power.values()):
                raise RuntimeError(f"单端功率回读异常 {power}")
        else:
            power = self.bal_power
        self.save("block", power_dBm=power, catalog=self.scpi("CALC1:PAR:CAT:EXT?"),
                  true_mode=true_mode, retry10=retry10)
        for label in PLAN:
            self.progress(f"{label} 设置波修正")
            request = label.removesuffix("2")
            try:
                self.scpi(WAVE+request)
            except ui.Rejected:
                self.save("notice", message=label+"_REJECTED")
                continue
            for attempt in (1, 2):
                before = self.state(standard)
                self.progress(f"{label} 第 {attempt} 次单扫")
                self.scpi(SWEEP+"SING")
                at_trigger = self.last
                self.expect("*OPC?", "1")
                at_done = self.last
                self.progress(f"{label} 读取状态和迹线")
                after = self.state(standard)
                samples, flags = self.signals(standard)
                final = self.state(standard)
                models = {x["model"] for x in (before, after, final)} | {at_trigger, at_done}
                models.update(x["model"] for x in samples.values() if "model" in x)
                self.observed8 |= "TERM8" in models
                if len(models) != 1:
                    flags.append("MODEL_CHANGED")
                if before != after or final != after:
                    flags.append("STATE_CHANGED")
                if after["true_ports"] != [true_mode, true_mode] or (
                        not standard and after["ports"] != [1, 3, 2, 4]):
                    flags.append("TOPOLOGY_CHANGED")
                if after["wave"] != request:
                    flags.append("WAVE_CHANGED")
                self.save("scan", label=label, attempt=attempt, before=before, after=after,
                          trigger_model=at_trigger, done_model=at_done, final=final,
                          flags=flags, traces=samples, terms=self.terms)
                print(f"{name:6} {label:5} {after['model']:6}  {','.join(flags) or 'recorded'}")
                if not {"MODEL_CHANGED", "STATE_CHANGED"}.intersection(flags):
                    break
        if not standard:
            self.progress("检查连续扫描与 Hold")
            # Reproduce the old panel's transition without using continuous data.
            self.select("SDD21")
            self.scpi(SWEEP+"CONT")
            time.sleep(.3)
            self.probe("CONT + 300 ms")
            self.scpi(SWEEP+"HOLD")
            self.expect("*OPC?", "1")

    def run(self):
        self.prepare()
        self.stage = "SINGLE_ENDED"
        self.progress("创建单端迹线")
        self.names["S11"] = self.names["SDD21"]
        # Keep only the default S11 when entering the original panel layout.
        for key in SINGLE[1:]:
            self.define(key, key)
        for key, param in ui.RECEIVERS.items():
            self.define(key, param)
        self.block("STD")
        self.progress("清理临时单端迹线")
        self.select("S11")
        for key in (*SINGLE[1:], *ui.RECEIVERS):
            self.scpi(f"CALC1:PAR:DEL '{self.names.pop(key)}'")
        self.stage = "LAYOUT"
        self.progress("配置平衡拓扑及显示")
        self.layout()
        self.progress("窗口和迹线配置完成")
        self.block("SE")
        self.block("TM", True)
        self.block("BACK")
        if self.observed8:
            # Never request TERM8. Keep the native round intact before the retry.
            self.block("SE10", retry10=True)
            self.block("TM10", True, retry10=True)
            self.block("BACK10", retry10=True)
        self.save("end", model=self.probe("final HOLD"))



def acquire(device, folder):
    folder.mkdir(parents=True, exist_ok=False)
    with (folder/"io.txt").open("x", encoding="utf-8") as log, \
         (folder/"events.jsonl").open("x", encoding="utf-8") as events:
        runner = Auto(device, log, events)
        stop = Event()
        watcher = Thread(target=runner.watch, args=(stop,), daemon=True)
        watcher.start()
        try:
            runner.run()
        except Exception as err:
            runner.save("abort", reason=type(err).__name__)
            raise
        finally:
            stop.set()
            watcher.join()
            analyze.report(folder)
            with ZipFile(folder/"share.zip", "w", ZIP_DEFLATED) as archive:
                for name in ("report.txt", "states.csv", "observations.csv", "events.jsonl"):
                    archive.write(folder/name, name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--sim", action="store_true")
    options.add_argument("--replay", type=Path, metavar="RUN_DIR")
    options.add_argument("--plan", action="store_true")
    parser.add_argument("--visa", default=ui.DEFAULT)
    args = parser.parse_args()
    if args.replay:
        analyze.report(args.replay)
        return
    ui.check_file()
    if args.plan:
        print("STD → SE → TM → BACK，每组 RESP/ACT/MATC/ACT2。"
              "若扫描观察到 TERM8，再请求 TERM10 复核 SE10/TM10/BACK10。")
        return
    ui.check_address(parser, args.visa)
    import pyvisa
    folder = ui.HERE / "runs" / (datetime.now().strftime("%Y%m%d_%H%M%S_")+uuid4().hex[:6])
    print("本次目录", folder)
    with ExitStack() as stack:
        rm = pyvisa.ResourceManager()
        stack.callback(rm.close)
        device = rm.open_resource(args.visa)
        stack.callback(device.close)
        device.timeout = 240000
        try:
            acquire(device, folder)
        except Exception as exc:
            print(f"采集中止：{exc}。请查看本次目录的 report.txt 和本地 io.txt。", file=sys.stderr)
            raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
