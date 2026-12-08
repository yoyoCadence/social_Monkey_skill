#!/usr/bin/env python3
"""Report routing, live reading, and captured evidence as separate checks."""

import argparse
import json
from collections import Counter
from pathlib import Path

import evidence_record
from read_social import route_url
from verify_shares import CONTROLS, verify


CASES = Path(__file__).resolve().parents[1] / "references" / "verification_cases.json"


def check_routes(cases):
    checks = []
    for label, url, expected in cases:
        actual = route_url(url)
        mismatches = [key for key, value in expected.items() if actual.get(key) != value]
        checks.append({"case": label, "platform": expected["platform"], "mode": "route_only",
                       "outcome": "failed" if mismatches else "passed", "mismatched_fields": mismatches})
    return checks


def check_record(label, record):
    counts = Counter(section["kind"] for section in record["sections"]
                     if section["text"].strip() or section["kind"] == "frame" and section.get("asset"))
    if not counts:
        outcome = "unavailable"
    else:
        outcome = "partial" if record["status"] != "text" else "passed"
    return {"case": label, "platform": record["source"].get("platform"), "mode": "saved_evidence",
            "outcome": outcome, "evidence_counts": dict(counts)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", choices=("chatgpt", "claude"), action="append", default=[],
                        help="Run the existing public guest control for a chosen platform.")
    parser.add_argument("--record", type=Path, action="append", default=[],
                        help="Include an approved local evidence record without its content.")
    args = parser.parse_args()
    try:
        routes = check_routes(evidence_record.load_json(CASES, 64 * 1024))
        extra = [check_record(f"record-{i}", evidence_record.load(path)) for i, path in enumerate(args.record, 1)]
        controls = [case for case in CONTROLS if case[0].removesuffix("-control") in args.live]
        live = verify(controls, None, require_both_roles=True)["checks"] if controls else []
    except (OSError, ValueError) as error:
        parser.error(str(error))
    live = [{**check, "mode": "live_guest"} for check in live]
    print(json.dumps({"routing": routes, "saved_evidence": extra, "live": live}, ensure_ascii=False, indent=2))
    outcomes = {check["outcome"] for check in [*routes, *extra, *live]}
    if "failed" in outcomes:
        return 1
    return 0 if outcomes == {"passed"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
