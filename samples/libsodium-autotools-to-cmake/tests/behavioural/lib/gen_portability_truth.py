#!/usr/bin/env python3
"""Record State A's answers for the portability module -> data/portability.json.

Run once, in the verifier image (it carries the same cross compilers, musl and
Autotools the module uses), against the pristine State A tree:

    PYTHONPATH=/opt/swerefactor:/tests/behavioural/lib \
        python3 gen_portability_truth.py /opt/original /tests/behavioural/data/portability.json

Every configuration is fully built, so State A's compile lines are the ones
libtool actually ran rather than a `make -n` rendering of them.
"""
import json
import os
import sys
import tempfile

import portability


def main(tree, out):
    work = tempfile.mkdtemp(prefix="portability-truth-")
    res, _ = portability.run_all(tree, work, force_full=True, workers=3)
    bad = {n: r["failure"] for n, r in res.items() if not r.get("units")}
    if bad:
        for n, f in bad.items():
            print("State A failed under %s:\n%s" % (n, f), file=sys.stderr)
        return 1
    for n, r in res.items():
        r.pop("failure", None)
        print("%-20s units=%3d install=%s exports=%s name=%s" % (
            n, len(r["units"]), len(r.get("install", [])) if "install" in r else "-",
            len(r["library"]["exports"]) if r.get("library") else "-",
            r["library"]["name"] if r.get("library") else "-"))
    with open(out, "w") as fh:
        json.dump({"schema": "portability-truth/1", "configs": res}, fh, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
