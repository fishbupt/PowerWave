# /// script
# requires-python = ">=3.10"
# dependencies = ["pyvisa>=1.13"]
# ///
"""Interactive power-wave comparison on a fresh four-port N5247B Simulator CH1."""
import argparse
from contextlib import ExitStack
import hashlib
import math
from pathlib import Path
import re
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parent
DUT = HERE / "true_mode_raw.s4p"
DEFAULT = "TCPIP0::127.0.0.1::hislip0::INSTR"
CS = "SENS1:CORR:CSET:"
BAL = "CALC1:FSIM:BAL:"
TM = BAL + "BPOR1:STIM:TRU:STAT"
FREQ = (1, 1.25, 1.5, 1.75, 2)
WAVES = {"a": "ACT", "m": "MATC", "r": "RESP"}
RECEIVERS = {"B1": "b2,1", "D1": "b4,1", "B3": "b2,3", "D3": "b4,3"}
# The second ratio is inverted so that its denominator is nonzero at 1 GHz.
RATIOS = {"Q1": ("D1", "B1"), "Q3inv": ("B3", "D3")}


def settings():
    terms = {"ResponseTracking(b2)": (1, 1, 1, 2, 1)}
    for port, values in [(2, (0, 0, .25, 0, 0)), (1, (0, 0, 0, 0, .2))]:
        for src in range(1, 5):
            name = "SourceMatch" if src == port else "LoadMatch"
            terms[f"{name}({port},{src})"] = values
    return terms


def check_file():
    data = DUT.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != "5cc807bfce3b01f493a9f3de1780f776f5293d324abdc3beebe75fd18645f946":
        raise ValueError("请使用仓库原版 true_mode_raw.s4p。")


def vector(reply):
    v = [float(x) for x in reply.split(",")]
    if len(v) != 10 or not all(math.isfinite(x) and abs(x) < 1e20 for x in v):
        raise ValueError("未收到五个有效复数点。请检查扫描、校准和 Trace 状态。")
    return [complex(a, b) for a, b in zip(v[::2], v[1::2])]


def ratios(data):
    return {key: [n / d if abs(d) > 1e-12 else None for n, d in zip(data[num], data[den])]
            for key, (num, den) in RATIOS.items()}


class Rejected(RuntimeError):
    """Instrument returned a SCPI error, distinct from a transport failure."""


class Panel:
    def __init__(self, dev, log):
        self.dev, self.log = dev, log
        self.token = "TM" + uuid4().hex[:10].upper()
        self.names, self.ids, self.eq = {}, {}, set()
        self.baseline = {}

    def io(self, cmd):
        print(">", cmd, file=self.log, flush=True)
        if "?" in cmd.split(" ", 1)[0]:
            raw = self.dev.query(cmd).strip()
            if cmd != "*IDN?":
                print("<", raw, file=self.log, flush=True)
            return raw.strip("\"'")
        self.dev.write(cmd)

    def scpi(self, cmd):
        reply = self.io(cmd)
        errors = []
        for _ in range(20):
            err = self.io("SYST:ERR?")
            if int(err.split(",")[0]) == 0:
                break
            errors.append(err)
        if errors:
            raise Rejected(f"{cmd} → {' / '.join(errors)}")
        return reply

    def expect(self, query, *choices):
        reply = self.scpi(query).strip().upper().lstrip("+")
        if reply not in choices:
            raise RuntimeError(f"{query} 返回 {reply}，预期 {choices}")
        return reply

    def select(self, key):
        self.scpi(f"CALC1:PAR:SEL '{self.names[key]}'")

    def preflight(self):
        check_file()
        if not str(DUT).isascii():
            raise ValueError("请将仓库放到英文路径下，确保 VISA 可以发送文件名。")
        parts = self.scpi("*IDN?").split(",")
        if len(parts) < 4 or parts[1].strip().upper() != "N5247B":
            raise RuntimeError("仅用于 N5247B Simulator。")
        self.expect("SYST:SIM:DUT:NOIS:STAT?", "0", "1", "OFF", "ON")
        self.expect("SENS1:CORR:STAT?", "0", "OFF")
        ports = self.scpi("SOUR1:CAT?")
        if not all(re.search(rf"\bPort\s*{p}\b", ports, re.I) for p in range(1, 5)):
            raise RuntimeError("需要四端口 N5247B，当前源目录为 " + ports)
        cat = self.scpi("CALC1:PAR:CAT:EXT?").split(",")
        if (len(cat) != 2 or cat[1].upper() != "S11" or
                not re.fullmatch(r"[\w-]+", cat[0]) or self.scpi("DISP:CAT?").lstrip("+") != "1"):
            raise RuntimeError("请使用仅有默认 S11 和一个窗口的独立模拟器会话。")
        self.names["SDD21"] = cat[0]
        self.firmware = parts[3].strip()
        print(f"N5247B {parts[3]}，本次新建 {self.token}。本地调试日志 {self.log.name}")

    def model(self):
        return self.expect("SENS1:CORR:MOD?", "TERM10", "TERM8")

    def verify_cal(self):
        self.expect(CS + "NAME?", self.token)
        self.expect("SENS1:CORR:STAT?", "1", "ON")
        model = self.model()
        terms = {}
        for key, values in settings().items():
            got = vector(self.scpi(CS + f'ETERM? "{key}"'))
            terms[key] = [[v.real, v.imag] for v in got]
            if max(abs(a - b) for a, b in zip(got, values)) > 1e-6:
                raise RuntimeError(f"{key} 回读不符，暂停比较。")

        self.terms = terms
        return model

    def calibrate(self):
        self.select("SDD21")  # still the stock S11
        self.scpi(CS + f"CRE:DEF '{self.token}','Full 4P+(1,2,3,4)'")
        self.expect(CS + "NAME?", self.token)
        self.scpi("SENS1:CORR:STAT ON")
        catalog = self.scpi(CS + "ETER:CAT?").replace(" ", "")
        absent = [key for key in settings() if key not in catalog]
        if absent:
            raise RuntimeError(f"CalSet 缺少 {absent}")
        for key, values in settings().items():
            self.expect(CS + "NAME?", self.token)
            pairs = ",".join(f"{v},0" for v in values)
            self.scpi(CS + f'ETERM "{key}",{pairs}')
        self.expect(CS + "NAME?", self.token)
        for cmd in (CS + "SAVE", "SENS1:CORR:STAT OFF", "SENS1:CORR:STAT ON"):
            self.scpi(cmd)
        self.expect("*OPC?", "1")
        self.verify_cal()

    def style(self, key, title, fmt, step, level, marks=()):
        self.select(key)
        mid = int(self.scpi("CALC1:PAR:MNUM?"))
        self.ids[key] = mid
        self.scpi("CALC1:FORM " + fmt)
        print(f"  Tr{mid}  {title}")
        try:
            for suffix in (f"TITL:DATA '{title}'", "TITL:STAT ON", f"Y:PDIV {step}", f"Y:RLEV {level}"):
                self.scpi(f"DISP:MEAS{mid}:" + suffix)
        except Rejected as err:
            print("显示样式部分未应用，仍可按 Tr 编号读取。", err)
        for n, f in enumerate(marks, 1):
            try:
                self.scpi(f"CALC1:MARK{n}:STAT ON")
                self.scpi(f"CALC1:MARK{n}:X {f*1e9:.0f}")
            except Rejected as err:
                print(f"Tr{mid} 的 M{n} 未能设为 {f:g} GHz。", err)

    def define(self, key, param):
        self.names[key] = self.token + key
        self.scpi(f"CALC1:PAR:DEF:EXT '{self.names[key]}','{param}'")
        self.select(key)

    def feed(self, key, win, trace):
        self.scpi(f"DISP:WIND{win}:TRAC{trace}:FEED '{self.names[key]}'")

    def layout(self):
        self.select("SDD21")
        self.scpi(BAL + "DEV BBAL")
        self.scpi(BAL + "TOP:BBAL:PPOR 1,3,2,4")
        for key in ("SDD21", "SCC21"):
            if key == "SCC21":
                self.define(key, "S11")
            self.scpi(BAL + "PAR:STAT ON")
            self.scpi(BAL + "PAR:BBAL:DEF " + key)
            self.expect(BAL + "PAR:BBAL:DEF?", key)
            if key == "SCC21":
                self.feed(key, 1, 2)
            self.style(key, key, "MLOG", 2, -8)
        for win in (2, 3):
            self.scpi(f"DISP:WIND{win}:STAT ON")
        for index, (key, param) in enumerate(RECEIVERS.items()):
            self.define(key, param)
            self.feed(key, 2 + index // 2, 1 + index % 2)
            self.style(key, key[0] + "_src" + key[1], "MLOG", 5, -25, (1.25,))
        for n, (key, (num, den)) in enumerate(RATIOS.items(), 1):
            self.define(key, "S11")
            expr = f"Tr{self.ids[num]}/Tr{self.ids[den]}"
            try:
                self.scpi(f'CALC1:EQU:TEXT "{expr}"')
                if self.scpi("CALC1:EQU:VAL?").upper().lstrip("+") not in ("1", "ON"):
                    raise Rejected(expr + " 无效")
                self.scpi("CALC1:EQU:STAT ON")
                if not self.eq:
                    self.scpi("DISP:WIND4:STAT ON")
                self.feed(key, 4, n)
            except Rejected as err:
                print("方程迹线不可用，改看窗口 2、3 和终端复数比值。", err)
                self.scpi(f"CALC1:PAR:DEL '{self.names[key]}'")
                continue
            self.eq.add(key)
            self.style(key, f"Re_{num}_over_{den}", "REAL", .5, 0, (1.25, 1.5, 1.75))
        self.scpi("DISP:ARR TILE")

    def prepare(self):
        self.preflight()
        for cmd in ("SENS1:SWE:MODE HOLD", "FORM:DATA ASC", "SENS1:SWE:TYPE LIN",
                    "SENS1:FREQ:STAR 1E9", "SENS1:FREQ:STOP 2E9", "SENS1:SWE:POIN 5",
                    "SENS1:BAND 1000", "SENS1:AVER OFF", "SOUR1:POW:COUP ON",
                    "SOUR1:POW -10", "SENS1:CORR:MOD TERM10", "SENS1:CORR:WAVE:NORM POW",
                    "SYST:SIM:DUT:NOIS:STAT OFF", f'SYST:SIM:DUT:FILE "{DUT}"'):
            self.scpi(cmd)
        self.expect("*OPC?", "1")
        self.expect("SYST:SIM:DUT:NOIS:STAT?", "0", "OFF")
        self.calibrate()

    def setup(self):
        self.prepare()
        self.layout()
        self.capture("s", "ACT")

    def stimulus(self, true_mode):
        self.select("SDD21")
        target = "ON" if true_mode else "OFF"
        if true_mode:
            print("正在打开真差分。首次 IFMUX Cal 若要求重启，请完成后在新会话重跑。")
        for port in (1, 2):
            self.scpi(BAL + f"BPOR{port}:STIM:TRU:STAT {target}")
        self.expect("*OPC?", "1")
        if true_mode:
            self.scpi("SOUR1:POW:COUP OFF")
            self.bal_power = {}
            names = [s.strip(" \"'") for s in self.scpi("SOUR1:CAT?").split(",")]
            for port in (1, 2):
                for offset in ("PHAS", "POW"):
                    self.scpi(BAL + f"BPOR{port}:OFFS:{offset} 0")
                src = next((x for x in names if re.fullmatch(rf"bal(?:anced)?\s*port\s*{port}", x, re.I)),
                           f"Bal Port {port}")
                self.scpi(f'SOUR1:POW -6.9897,"{src}"')
                self.bal_power[src] = float(self.scpi(f'SOUR1:POW? "{src}"'))
                if abs(self.bal_power[src] + 6.9897) > .05:
                    raise RuntimeError(f"{src} 功率回读不符。")
        else:
            self.scpi("SOUR1:POW:COUP ON")
            self.scpi("SOUR1:POW -10")
        for port in (1, 2):
            self.expect(BAL + f"BPOR{port}:STIM:TRU:STAT?", target, str(int(true_mode)))

    def status(self):
        self.select("SDD21")
        ports = tuple(int(i) for i in self.scpi(BAL + "TOP:BBAL:PPOR?").split(","))
        if ports != (1, 3, 2, 4):
            raise RuntimeError(f"端口映射已改变 {ports}")
        tm = self.expect(TM + "?", "0", "1", "OFF", "ON") in ("1", "ON")
        tm2 = self.expect(BAL + "BPOR2:STIM:TRU:STAT?", "0", "1", "OFF", "ON") in ("1", "ON")
        if tm != tm2:
            print("提示：两端 True Mode 状态不同，本次只检查正向。")
        self.verify_cal()
        wave = self.expect("SENS1:CORR:WAVE?", *WAVES.values())
        return tm, wave

    def report(self, tm, wave, model):
        data = {}
        for key in RECEIVERS:
            self.select(key)
            data[key] = vector(self.scpi("CALC1:DATA? SDATA"))
        result = ratios(data)
        print(f"\n{'True Mode' if tm else '单端逐次激励'}  {wave}  {self.token}  {model}")
        if model != "TERM10":
            print("当前为 TERM8，仅显示观测值，不能套用 TERM10 预测。")
        print("GHz          D1/B1           B3/D3         |D1|-|B1| (dB)")
        for k, f in enumerate(FREQ):
            a, b = result["Q1"][k], result["Q3inv"][k]
            left, right = (f"{z:+.4f}" if z is not None else "无效" for z in (a, b))
            db = f"{20 * math.log10(abs(a)):+.3f}" if a else "—"
            print(f"{f:.2f}   {left:>16}  {right:>16}     {db}")
        for key in sorted(self.eq):
            self.select(key)
            try:
                points = [float(v) for v in self.scpi("CALC1:DATA? FDATA").split(",")]
                if len(points) != 5 or any(z is None or not math.isclose(x, z.real, abs_tol=1e-3)
                                           for x, z in zip(points, result[key])):
                    print(f"注意：{key} 显示与 B、D 复数复算不符。以终端为准，检查方程或激励映射。")
            except (Rejected, ValueError) as err:
                print("无法核对方程显示。", err)
        if not tm:
            self.baseline[model, wave] = result["Q1"]
        elif (model, wave) in self.baseline:
            print("1.25 GHz 同修正模式下 D1/B1 的单端基线与本次值：",
                  self.baseline[model, wave][1], "→", result["Q1"][1])
        expected = (-1, 1) if tm else (0, 0)
        if any(z is None or abs(z - goal) > .02
               for z, goal in zip((result["Q1"][0], result["Q3inv"][0]), expected)):
            print("1 GHz 对照未通过，请先核对激励映射和 Dummy DUT 双源支持，暂不判断修正差异。")

    def capture(self, mode=None, wave=None):
        self.scpi("SENS1:SWE:MODE HOLD")
        self.expect("*OPC?", "1")
        self.expect(CS + "NAME?", self.token)
        if mode:
            # A topology change can restore the firmware default wave correction.
            wave = wave or self.expect("SENS1:CORR:WAVE?", *WAVES.values())
            self.stimulus(mode == "t")
        if wave:
            self.scpi("SENS1:CORR:WAVE " + wave)
        tm, actual = self.status()
        if wave and wave != actual:
            raise RuntimeError(f"预期 {wave}，读到 {actual}")
        for _ in range(2):
            before = self.model()
            self.scpi("SENS1:SWE:MODE SING")
            self.expect("*OPC?", "1")
            if self.status() != (tm, actual):
                raise RuntimeError("单扫过程中激励或波修正状态改变。")
            after = self.model()
            if before == after:
                break
            print(f"扫描中模型变化 {before} → {after}，丢弃本扫并重扫。")
        else:
            raise RuntimeError("扫描中模型反复变化，请运行自动诊断。")
        self.report(tm, actual, after)
        self.select("SDD21")
        self.scpi("SENS1:SWE:MODE CONT")
        continuous = self.model()
        if continuous != after:
            print(f"恢复连续扫描后模型变为 {continuous}，与上述单扫不同。")

    def interact(self):
        while True:
            try:
                key = input("\n[t] 真差分  [s] 单端  [a/m/r] ACT/MATC/RESP  [回车] 读取当前  [q] 保留界面退出 > ").strip().lower()
            except EOFError:
                return
            if key == "q":
                return
            if key in ("s", "t"):
                self.capture(key)
            elif key in WAVES or not key:
                self.capture(wave=WAVES.get(key))


def check_address(parser, address):
    if not re.fullmatch(r"TCPIP\d*::(?:127\.0\.0\.1|localhost)::hislip\d+::INSTR", address, re.I):
        parser.error("仅支持本机 Simulator 的 HiSLIP 地址。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sim", action="store_true", help="连接本机四端口 N5247B Simulator")
    parser.add_argument("--visa", default=DEFAULT)
    args = parser.parse_args()
    if not args.sim:
        check_file()
        print("离线预览，未连接仪器。加 --sim 启动。")
        print("W1 Sdd21/Scc21   W2 B1/D1   W3 B3/D3   W4 Re(D1/B1), Re(B3/D3)")
        print("1.25 GHz ACT 预测：D1/B1 从 +0.2 变为 -1.3333，B3/D3 从 +0.4 变为 +1.1667。")
        return
    check_address(parser, args.visa)
    import pyvisa
    with ExitStack() as stack:
        rm = pyvisa.ResourceManager()
        stack.callback(rm.close)
        dev = rm.open_resource(args.visa)
        stack.callback(dev.close)
        dev.timeout = 240000
        logfile = HERE / ("panel_" + uuid4().hex[:10] + ".log")
        log = stack.enter_context(logfile.open("x", encoding="utf-8"))
        panel = Panel(dev, log)
        try:
            panel.setup()
            panel.interact()
        except Exception as exc:
            print(f"配置或读取中止：{exc}\n请检查本地日志 {logfile}，未自动清除已配置的内容。", file=sys.stderr)
            raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
