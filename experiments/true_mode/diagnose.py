"""Read-only diagnostics for a local auto_verify run. No VISA or instrument access."""
import argparse
import json
from pathlib import Path

from analyze import FREQ, PAIRS, TOL, distance, num, observed, value


def locate(target, root=Path(__file__).resolve().parent / "runs"):
    if Path(target).is_dir():
        return Path(target)
    matches = []
    for file in root.glob("*/events.jsonl"):
        with file.open(encoding="utf-8") as stream:
            try:
                start = json.loads(stream.readline())
            except ValueError:
                continue
        if start.get("event") == "start" and start["calset"] == target.upper():
            matches.append(file.parent)
    if len(matches) != 1:
        raise ValueError(f"找到 {len(matches)} 次匹配的采集，请指定含 events.jsonl 的本次运行目录。")
    return matches[0]


def invalid_reason(reply):
    fields = reply.split(",")
    if len(fields) != 2 * len(FREQ):
        return f"field_count={len(fields)}"
    bad = []
    for i, freq in enumerate(FREQ):
        try:
            if all(abs(float(x)) < 1e20 for x in fields[2*i:2*i+2]):
                continue
        except ValueError:
            pass
        bad.append(f"F{i}({freq}GHz)")
    return "invalid=" + ",".join(bad) if bad else "finite_reply"


def invalid_details(path, scans, token):
    # Align every S/R response with the selected trace and saved data. Never
    # attribute a bad point to a stage when the two logs cannot be paired.
    if not path.is_file():
        return ["io.txt missing; invalid points unknown"]
    lines = path.read_text(encoding="utf-8").splitlines()
    selected = ""
    replies = []
    for i, line in enumerate(lines):
        if line.startswith("> CALC1:PAR:SEL "):
            selected = line.split("'")[1]
        if line in ("> CALC1:DATA? SDATA", "> CALC1:DATA? RDATA"):
            if i+3 >= len(lines) or not lines[i+1].startswith("< ") or lines[i+2] != "> SYST:ERR?":
                return ["io.txt incomplete; invalid points unknown"]
            code = int(lines[i+3].removeprefix("< ").split(",")[0])
            replies.append((selected, line.split()[-1], lines[i+1][2:].strip("\"'"), code))
    expected = [(s, key, kind, data[kind]) for s in scans for key, data in s["traces"].items()
                for kind in ("SDATA", "RDATA") if kind in data]
    mismatch = ["io.txt / events.jsonl mismatch; invalid points unknown"]
    if len(replies) != len(expected):
        return mismatch
    stock = replies[0][0] if replies else ""
    if not stock or stock.startswith(token):
        return mismatch
    result = []
    for (name, kind, reply, code), (s, key, want, saved) in zip(replies, expected):
        if kind != want or name != (stock if key in ("S11", "SDD21") else token+key):
            return mismatch
        if saved is not None:
            if code or list(map(float, reply.split(","))) != [x for point in saved for x in point]:
                return mismatch
        else:
            reason = f"SCPI={code}" if code else invalid_reason(reply)
            result.append(f"{s['stage']} {s['label']}#{s['attempt']} {key} {kind} {reason}")
    return result


def diagnose(folder):
    events = [json.loads(line) for line in (folder/"events.jsonl").read_text(encoding="utf-8").splitlines()]
    token = next(e["calset"] for e in events if e["event"] == "start")
    scans = [e for e in events if e["event"] == "scan"]
    if not scans:
        raise ValueError("没有可分析的扫描。")
    print(token, "ACT diagnostic only. Order: D1/B1, B3/D3. F0=1 GHz, F1=1.25 GHz")
    for s in scans:
        if s["label"] != "ACT":
            continue
        print(s["stage"], s["after"]["model"], "flags=" + (",".join(s["flags"]) or "-"))
        for kind in ("RDATA", "SDATA"):
            q = [observed(s, p, i, kind) for i in (0, 1) for p in PAIRS]
            tag = "OTHER"
            if None in q:
                tag = "UNAVAILABLE"
            elif all(distance(x,y) <= .02 for x,y in zip(q, (0,0,.2,.4))):
                tag = "SE_LIKE"
            elif all(distance(x,y) <= .02 for x,y in zip(q, (-1,1,-4/3,7/6))):
                tag = "DM_CM_LIKE"
            print(f"  {kind} F0=({num(q[0])},{num(q[1])}) F1=({num(q[2])},{num(q[3])}) {tag}")
    for s in scans:
        for eq, pair in zip(("Q1", "Q3inv"), PAIRS):
            if eq+"_DISPLAY_MISMATCH" not in s["flags"]:
                continue
            for i in range(len(FREQ)):
                q = observed(s, pair, i)
                shown = value(s, eq, "FDATA", i)
                if q is None or distance(shown, q.real) > TOL:
                    den = value(s, PAIRS[pair][1], "SDATA", i)
                    print(s["stage"], s["label"], eq, f"F{i} q={num(q)} display={num(shown)} denominator={num(den)}")
    if any(f.endswith(("_SDATA_INVALID", "_RDATA_INVALID")) for s in scans for f in s["flags"]):
        try:
            details = invalid_details(folder/"io.txt", scans, token)
        except (OSError, ValueError, IndexError):
            details = ["io.txt unreadable; invalid points unknown"]
        for line in details:
            print(line)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", help="CalSet name or run directory")
    try:
        diagnose(locate(parser.parse_args().run))
    except (OSError, ValueError, StopIteration) as exc:
        parser.error(str(exc) or "没有找到采集开始记录。")
