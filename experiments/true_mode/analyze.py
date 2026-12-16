"""Replay the true-mode observations without VISA or instrument writes."""
import csv
import json
import math

FREQ = (1, 1.25, 1.5, 1.75, 2)
TOL = 1e-3
PAIRS = {"D1/B1": ("D1", "B1"), "B3/D3": ("B3", "D3")}


def value(scan, key, kind, i):
    if scan is None:
        return None
    points = scan["traces"].get(key, {}).get(kind)
    if not points:
        return None
    return points[i] if kind == "FDATA" else complex(*points[i])


def div(a, b):
    if a is None or b is None or abs(b) < max(1e-12, 1e-4 * abs(a)):
        return None
    return a / b


def distance(a, b):
    return abs(a-b) if a is not None and b is not None else math.inf


def observed(scan, pair, i, kind="SDATA"):
    return div(*(value(scan, key, kind, i) for key in PAIRS[pair]))


def prediction(tm, pair, wave, i):
    # Conditional TERM10 predictions for ideal relative phases, not firmware output.
    if i == 0:
        return (-1 if pair == "D1/B1" else 1) if tm else 0
    q = (-4/3 if tm else .2) if pair == "D1/B1" else (7/6 if tm else .4)
    multiplier = .9 if i == 2 and wave != "MATC" else 2 if i == 3 and wave == "RESP" else 1
    return q * multiplier if pair == "D1/B1" else q / multiplier


def usable(scan):
    return scan is not None and not any("DISPLAY" not in flag and "RDATA" not in flag
                                        for flag in scan["flags"])


def model(scan):
    return scan["after"]["model"] if scan else "MISSING"


def common_model(*scans):
    return all(map(usable, scans)) and len(set(map(model, scans))) == 1


def drift(a, b, kind="SDATA"):
    if not common_model(a, b):
        return math.inf
    return max(distance(observed(a, p, i, kind), observed(b, p, i, kind))
               for p in PAIRS for i in range(5))


def raw_change(a, b, pair, i):
    # Reject changing relative phase OR common amplitude, ignore global phase rotation.
    d = distance(observed(a, pair, i, "RDATA"), observed(b, pair, i, "RDATA"))
    for key in PAIRS[pair]:
        x, y = (value(s, key, "RDATA", i) for s in (a, b))
        if x is None or y is None:
            return math.inf
        d = max(d, abs(abs(x)-abs(y)) / max(abs(x), abs(y), .01))
    return d


def num(x):
    if x is None or not math.isfinite(abs(x)):
        return "NA"
    if isinstance(x, complex) and abs(x.imag) > 1e-6:
        return f"{x:.5f}"
    return f"{x.real:.6g}"


def rows_to_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(header)
        writer.writerows(rows)


def components(x):
    return ("", "") if x is None else (x.real, x.imag)


def observations(scans):
    for s in scans:
        for i, freq in enumerate(FREQ):
            for pair, (n, d) in PAIRS.items():
                q = observed(s, pair, i)
                eq = "Q1" if pair == "D1/B1" else "Q3inv"
                shown = value(s, eq, "FDATA", i)
                valid10 = usable(s) and model(s) == "TERM10"
                tm = s["after"]["true_ports"][0]
                pred = prediction(tm, pair, s["after"]["wave"], i) if valid10 else None
                yield [s["stage"], s["label"], s["attempt"], s["after"]["wave"],
                       s["before"]["model"], model(s), "|".join(s["flags"]), freq, pair,
                       *components(value(s, n, "SDATA", i)), *components(value(s, d, "SDATA", i)),
                       *components(value(s, n, "RDATA", i)), *components(value(s, d, "RDATA", i)),
                       *components(q), pred, num(distance(q, pred)), shown,
                       num(distance(shown, q.real if q is not None else None))]


def controls(stage, group):
    a, repeat = group.get("ACT"), group.get("ACT2")
    if not common_model(a, repeat):
        return "STATE_OR_DATA"
    if drift(a, repeat) > TOL or drift(a, repeat, "RDATA") > TOL:
        return "REPEAT"
    if model(a) != "TERM10":
        return "TERM8_OBS_ONLY"
    tm = stage in ("TM", "TM10")
    if any(distance(observed(a, p, 0), prediction(tm, p, "ACT", 0)) > .02 for p in PAIRS):
        return "F0_MAPPING"
    if stage == "STD":
        expected = {"S21": [.45]*5, "S43": [.45]*5, "S23": [0]+[.18]*4,
                    "S41": [0]+[.09]*4, "S11": [0]*4+[.5], "S22": [0,.4,.4,.4,0]}
    else:
        expected = {"SDD21": [.45]+[.315]*4, "SCC21": [.45]+[.585]*4}
    if any(distance(value(a, key, "SDATA", i), x) > TOL
           for key, targets in expected.items() for i, x in enumerate(targets)):
        return "S_CONTROL"
    return "OK"


def checks(stage, group, control):
    a = group.get("ACT")
    lines = []
    for pair in PAIRS:
        tests = []
        for label, i, goal in (("MATC", 2, 1/.9), ("RESP", 3, 2), ("MATC", 4, 1)):
            b = group.get(label)
            k = div(observed(b, pair, i), observed(a, pair, i))
            if pair == "B3/D3":
                goal = 1/goal
            if not common_model(a, b):
                reason = "MIXED_OR_INVALID"
            elif control != "OK":
                reason = control
            elif raw_change(a, b, pair, i) > TOL:
                reason = "RAW_CHANGED_OR_MISSING"
            elif k is None:
                reason = "NO_RATIO"
            else:
                reason = "FIT" if abs(k-goal) <= TOL else "DEVIATION"
            tests.append(f"F{i}={num(k)}[{reason}]")
        q = observed(a, pair, 1)
        mode = stage in ("TM", "TM10")
        expected = prediction(mode, pair, "ACT", 1)
        f1 = control if control != "OK" else ("FIT" if distance(q, expected) <= TOL else "DEVIATION")
        lines.append(f"{stage:6} {pair}  F0={num(observed(a,pair,0))}  F1={num(q)}[{f1}]  " + "  ".join(tests))
    b = group.get("MATC")
    if stage in ("TM", "TM10") and control == "OK" and common_model(a, b) and raw_change(a,b,"D1/B1",4) <= TOL:
        q, got = (observed(x, "D1/B1", 4) for x in (a,b))
        rho = div(.45*q-.09, .45-.18*q) if q is not None else None
        if rho is not None and got is not None:
            alt = div(.09+.45*rho/.9, .45+.18*rho/.9)
            if alt is not None and distance(q, alt) > 2*TOL:
                lines.append(f"  F4 DM observed={num(got)}, preserve ACT error={num(distance(q,got))}, "
                             f"source-only error={num(distance(alt,got))}")
    return lines


def summary(events):
    groups = {}
    changes = []
    last = None
    for e in events:
        if e["event"] == "model" and e["model"] != last:
            changes.append(f"{e['stage']} {e['action']} {last or '-'} -> {e['model']}")
            last = e["model"]
        if e["event"] == "scan":
            groups.setdefault(e["stage"], {})[e["label"]] = e
    complete = bool(events and events[-1]["event"] == "end")
    start = next((e for e in events if e["event"] == "start"), {})
    lines = [f"N5247B Simulator {start.get('firmware', '?')}  {start.get('calset','?')}  "
             + ("FINISHED" if complete else "INCOMPLETE"),
             "Model readbacks (first observed after each action)", *changes]
    problems = [f"{e['stage']} {e.get('message', e.get('reason',''))}"
                for e in events if e["event"] in ("notice", "abort")]
    problems += [f"{e['stage']} {e['label']}#{e['attempt']} {','.join(e['flags'])}"
                 for e in events if e["event"] == "scan" and e["flags"]]
    lines.extend(problems)
    lines.append("Stage  RESP/ACT/MATC/ACT2  control  ACT repeat max |dQ|")
    state = {}
    for stage, group in groups.items():
        a = group.get("ACT")
        state[stage] = controls(stage, group)
        models = "/".join(model(group.get(w)) for w in ("RESP", "ACT", "MATC", "ACT2"))
        lines.append(f"{stage:6} {models}  {state[stage]}  {num(drift(a, group.get('ACT2')))}")
    lines.append("Local ratios only: F0,F1=ACT, F2=MATC/ACT, F3=RESP/ACT, F4=MATC/ACT. TERM8 is descriptive only.")
    for stage, group in groups.items():
        lines.extend(checks(stage, group, state[stage]))
    for se, tm, back in (("SE", "TM", "BACK"), ("SE10", "TM10", "BACK10")):
        if se not in groups:
            continue
        trio = [groups.get(k, {}).get("ACT") for k in (se, tm, back)]
        why = []
        if not complete or any(k not in groups for k in ("STD", se, tm, back)):
            why.append("INCOMPLETE")
        if not common_model(*trio):
            why.append("MODEL_OR_STATE")
        for k in ("STD", se, tm, back):
            if state.get(k) != "OK":
                why.append(k+"_"+state.get(k, "MISSING"))
        if common_model(trio[0], trio[2]) and drift(trio[0], trio[2]) > TOL:
            why.append("RETURN")
        std = groups.get("STD", {}).get("ACT")
        if common_model(std, trio[0]) and drift(std, trio[0]) > TOL:
            why.append("STD_vs_SE")
        lines.append(f"{se}/{tm}/{back} ACT comparison: " +
                     ("INCONCLUSIVE " + ",".join(why) if why else "CONTROLS_OK"))
    return "\n".join(lines) + "\n"


def report(folder):
    src = folder / "events.jsonl"
    events = [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines()]
    rows_to_csv(folder/"states.csv", ["stage", "action", "model"],
                ([e["stage"], e["action"], e["model"]] for e in events if e["event"] == "model"))
    scans = [s for s in events if s["event"] == "scan"]
    rows_to_csv(folder/"observations.csv",
                "stage,label,attempt,wave,before,after,flags,GHz,ratio,n_re,n_im,d_re,d_im,"
                "raw_n_re,raw_n_im,raw_d_re,raw_d_im,q_re,q_im,ideal10,abs_error,display,display_error".split(","),
                observations(scans))
    output = summary(events)
    (folder/"report.txt").write_text(output, encoding="utf-8")
    print(output, end="")
