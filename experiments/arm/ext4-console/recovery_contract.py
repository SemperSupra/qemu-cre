# SPDX-License-Identifier: MIT
"""Design-level bounded recovery contract. No Linux/card/host reset is issued."""
import itertools
import json

LIMIT = 2
EVENTS = ("ready","timeout","io-error","reset-ok","reset-error","stale-ready","fresh-ready","silence")
# state, attempts, generation, bound, isolation, recovered
INITIAL = ("probe",1,0,False,False,False)

def transition(state, event):
    phase, attempts, generation, bound, isolated, recovered = state
    if phase in ("bound","isolated"):
        return state
    if phase == "probe":
        if event == "ready":
            return ("bound",attempts,generation,True,False,False)
        if event in ("timeout","io-error","silence"):
            return ("reinit",attempts,generation+1,False,False,False)
    elif phase == "reinit":
        if event == "reset-ok":
            return ("verify",attempts+1,generation,False,False,False)
        if event in ("reset-error","timeout","silence"):
            return ("isolated",attempts,generation,False,True,False)
    elif phase == "verify":
        if event == "fresh-ready":
            return ("bound",attempts,generation,True,False,True)
        if event in ("timeout","io-error","silence"):
            return ("isolated",attempts,generation,False,True,False)
    return state

def require(test, label):
    if not test:
        raise ValueError(label)

def run(events):
    s = INITIAL
    for event in events:
        old = s
        s = transition(old,event)
        require(1 <= s[1] <= LIMIT and 0 <= s[2] <= 1, "attempt/generation bound")
        require(not (s[3] and s[4]), "bound while isolated")
        require(s[2] >= old[2] and s[1] >= old[1], "counter regression")
        require(old[0] not in ("bound","isolated") or old == s, "terminal reopening")
        if s[5] and not old[5]:
            require(old[0] == "verify" and event == "fresh-ready", "stale acceptance")
        if old[0] == "reinit":
            require(not s[3], "reset success is not readiness")
    return s

def main():
    checks = [
        (("ready",),"bound"),
        (("timeout","reset-ok","stale-ready","fresh-ready"),"bound"),
        (("timeout","reset-ok","stale-ready","timeout","fresh-ready"),"isolated"),
        (("io-error","reset-error","fresh-ready"),"isolated"),
        (("silence","reset-ok","silence","fresh-ready"),"isolated")
    ]
    for events, expected in checks:
        require(run(events)[0] == expected, "named control")
    count = 0
    result = {}
    for events in itertools.product(EVENTS,repeat=5):
        s = run(events)
        result[s[0]] = result.get(s[0],0) + 1
        count += 1
        # A bounded watchdog advances any remaining nonterminal phase.
        closed = run(events+("timeout",)*3)
        require(closed[0] in ("bound","isolated"),"nonterminal after watchdog")
    print(json.dumps({"scope":"recovery contract model only; no native recovery claim",
                      "cases":count,"states":result,"limit":LIMIT,
                      "controls":[[list(e),run(e)] for e,_ in checks]},sort_keys=True))
if __name__ == "__main__":
    main()
