"""N5247B Simulator PW05: collect or replay joint complex error terms."""
import argparse
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.PW02_04.run import DEFAULT_ADDRESS, run_sim
from experiments.PW05 import model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--sim", action="store_true", help="Configure a fresh simulator CH1 and collect PW05")
    action.add_argument("--replay", type=Path, help="Recompute results from a PW05 run folder")
    action.add_argument("--plan", action="store_true", help="Print planned blocks without opening VISA")
    parser.add_argument("--visa", default=DEFAULT_ADDRESS)
    args = parser.parse_args()
    if args.plan:
        for b in model.BLOCKS:
            print(b, model.DESCRIPTION[b])
        print(len(model.BLOCKS)*len(model.MODES), "single sweeps")
        return
    rows = run_sim(args.visa, model) if args.sim else model.analyze(args.replay)
    if any(row["status"] != "CONSISTENT" for row in rows):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
