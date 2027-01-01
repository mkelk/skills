#!/usr/bin/env python3
"""Writes what the third reader is given: each probable fault of judgement.json, with a stamp to copy into its verdict.

The third reader tries to prove each fault wrong: that the code does not do it, or that its stated harm cannot happen or
is meant. It never sees the questions or the answers, and never says how serious a harm is.

usage: third.py <work folder with judgement.json>
"""
import json, os, sys
from check import third_input


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    work = sys.argv[1]
    try:
        with open(os.path.join(work, "judgement.json"), encoding="utf-8") as f:
            faults = third_input(json.load(f))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise SystemExit("judgement.json cannot be read: %s" % e)
    out = os.path.join(work, "third-input.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"faults": faults}, f, indent=1)
    print("%d probable %s for the third reader: %s" % (len(faults), "fault" if len(faults) == 1 else "faults", out))


if __name__ == "__main__":
    main()
