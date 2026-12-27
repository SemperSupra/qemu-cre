#!/usr/bin/env python3
"""Explicit QEMU source identities for the bounded R6P forward-port cells."""
import argparse

PIN_VERSIONS = {
    "9751c62358073580cbf330a4df22077a7c6a407c": (11, 1, 92),
    "88504569ca0b866453260fbc01f7990bbbf40b47": (11, 2, 0),
}
KEYS = ("major", "minor", "micro")

def expected_version(pin):
    if not isinstance(pin, str) or pin not in PIN_VERSIONS:
        raise ValueError("unapproved QEMU source pin")
    return dict(zip(KEYS, PIN_VERSIONS[pin]))

def matches_version(pin, observed):
    expected = expected_version(pin)
    return (type(observed) is dict and observed.keys() == expected.keys()
            and all(type(observed[k]) is int and observed[k] == expected[k] for k in KEYS))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pin", choices=PIN_VERSIONS)
    args = parser.parse_args()
    print(".".join(str(expected_version(args.pin)[k]) for k in KEYS))
