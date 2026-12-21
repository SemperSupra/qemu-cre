# SPDX-License-Identifier: MIT
"""Deterministic design experiment, not a Linux runtime test.
Time is integer ticks, a read starts/finishes on the same tick.
Deadline inclusive; count budget is independent and never replenished.
"""
import json
from itertools import product

CAP = 32

def run(period, deadline, kind, threshold):
    ticks = []
    t = 0
    for i in range(1, CAP + 1):
        if t > deadline:
            return ("deadline", ticks)
        ticks.append(t)
        if (t if kind == "time" else i) >= threshold:
            return ("ready", ticks)
        if i == CAP:
            return ("cap", ticks)
        t += period
    raise RuntimeError("unreachable")

def reference(period, deadline, kind, threshold):
    schedule = [i * period for i in range(CAP) if i * period <= deadline]
    if kind == "read":
        eligible = threshold - 1
    else:
        eligible = (threshold + period - 1) // period
    if eligible < len(schedule):
        return ("ready", schedule[:eligible+1])
    return ("cap" if len(schedule) == CAP else "deadline", schedule)

def require(condition, label):
    if not condition:
        raise ValueError(label)

def main():
    outcomes = {}
    count = 0
    for period, deadline, kind in product((1,2,4,8), (0,1,7,30,31,32,63,100,248), ("time","read")):
        thresholds = range(0 if kind == "time" else 1, 260)
        for threshold in thresholds:
            actual = run(period, deadline, kind, threshold)
            require(actual == reference(period, deadline, kind, threshold), "oracle disagreement")
            require(len(actual[1]) <= CAP and all(t <= deadline for t in actual[1]), "bound")
            outcomes[actual[0]] = outcomes.get(actual[0], 0) + 1
            count += 1
    for threshold, expect in [(31,"ready"),(32,"ready"),(33,"cap")]:
        require(run(1,100,"read",threshold)[0] == expect, "read boundary")
    require(run(4,32,"time",32) == ("ready",list(range(0,33,4))), "inclusive deadline")
    require(run(4,31,"time",32)[0] == "deadline","deadline rejection")
    require(run(1,100,"time",50)[0] == "cap","fast polling may reject slow device")
    require(run(4,100,"time",50)[0] == "ready","paced sampling makes progress")
    require(run(4,100,"read",32)[0] == "deadline","pacing can hurt read-driven readiness")
    print(json.dumps({"scope":"deterministic policy model; no native evidence","cases":count,
                      "outcomes":outcomes,"cap":CAP,
                      "time50_deadline100":{str(p):run(p,100,"time",50) for p in (1,4)},
                      "read32_deadline100":{str(p):run(p,100,"read",32) for p in (1,4)}},sort_keys=True))
if __name__ == "__main__":
    main()
