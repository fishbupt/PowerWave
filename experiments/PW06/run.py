"""PW06: two-port 8-term / 10-term conversion checks (Python 3.10+)."""
import argparse
from pathlib import Path

from offline import verify
from simulator import DEFAULT_ADDRESS, analyze, run_sim


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--offline", action="store_true", help="no hardware or dependencies")
    modes.add_argument("--sim", action="store_true", help="configure a fresh N5247B Simulator CH1")
    modes.add_argument("--replay", type=Path, help="existing PW06 simulator run folder")
    p.add_argument("--visa", default=DEFAULT_ADDRESS)
    args = p.parse_args()
    if args.replay:
        result = analyze(args.replay)
    else:
        print(verify(), end="", flush=True)
        if not args.sim:
            return
        result = run_sim(args.visa)
    return {"PASS": 0, "INCONCLUSIVE": 2, "DEVIATION": 3}[result]


if __name__ == "__main__":
    raise SystemExit(main())
