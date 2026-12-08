#!/usr/bin/env python3
"""Verify public share readers and emit a report without conversation text."""

import argparse
import json
from pathlib import Path
from time import monotonic

from read_social import read_chatgpt, read_claude, route_url


CONTROLS = (
    ("chatgpt-control", "https://chatgpt.com/share/689880fa-1938-8004-8928-3441ac6a80bb", 15),
    ("claude-control", "https://claude.ai/share/a848f926-95db-4fd2-83e6-d497d5f71b1b", 16),
)
PAGE_SIZE = 250
ROLES = ("user", "assistant")
WAIT_CONDITIONS = ("verification_required", "rate_limited")
ACCESS_CONDITIONS = (*WAIT_CONDITIONS, "access_restricted")
SERVICE_CONDITIONS = ("network_unavailable", "upstream_unavailable", "http_error",
                      "share_unavailable", "redirect_refused", "response_too_large")


def assess(result, route, snapshot, expected_count, require_both_roles):
    status = result.get("status")
    if status == "unavailable":
        reason = result.get("reason")
        if reason in ACCESS_CONDITIONS:
            outcome = "blocked"
        elif reason in SERVICE_CONDITIONS:
            outcome = "unavailable"
        else:
            outcome = "failed"
        report = {"outcome": outcome, "reason": reason, "verified_messages": 0}
        if "http_status" in result:
            report["http_status"] = result["http_status"]
        return report

    expected_source = "provided_claude_snapshot" if snapshot else route["platform"] + "_public_share"
    if (status not in ("transcript", "partial") or result.get("source") != expected_source
            or result.get("url") != route["url"] or result.get("evidence_scope") != "shared_text"):
        return {"outcome": "failed", "reason": "unexpected_source", "verified_messages": 0}
    messages = result.get("messages")
    if not isinstance(messages, list) or not messages or not all(
        isinstance(message, dict) and message.get("role") in ROLES
        and isinstance(message.get("text"), str) and message["text"].strip()
        for message in messages
    ):
        return {"outcome": "failed", "reason": "missing_message_text", "verified_messages": 0}

    count = len(messages)
    total = result.get("total_messages")
    next_offset = result.get("next_offset")
    if (result.get("offset") != 0 or type(total) is not int or count > PAGE_SIZE or total < count
            or (next_offset is None and count != total)
            or (next_offset is not None and (next_offset != count or count != PAGE_SIZE or total == count))):
        return {"outcome": "failed", "reason": "unexpected_pagination", "verified_messages": 0}

    roles = {message["role"] for message in messages}
    report = {"outcome": "passed", "verified_messages": count, "declared_messages": total,
              "roles": sorted(roles), "limitations": result.get("limitations", [])}
    if expected_count is not None:
        report["expected_messages"] = expected_count
    if status == "partial" or next_offset is not None:
        reason = "reader_partial" if status == "partial" else "first_page_only"
        return {**report, "outcome": "partial", "reason": reason}
    if expected_count is not None and total != expected_count:
        return {**report, "outcome": "failed", "reason": "unexpected_message_count"}
    if require_both_roles and roles != set(ROLES):
        return {**report, "outcome": "failed", "reason": "missing_expected_role"}
    return report


def verify(cases, snapshot, require_both_roles):
    # Validate the full input list before making any network requests.
    routes = [(sample, route_url(url), expected_count) for sample, url, expected_count in cases]
    if any(route["kind"] not in ("chatgpt_share", "claude_share") for _, route, _ in routes):
        raise ValueError("Provide only public ChatGPT or Claude /share/ conversation links.")
    if snapshot and (len(routes) != 1 or routes[0][1]["platform"] != "claude"):
        raise ValueError("Use --snapshot with exactly one matching Claude share URL.")

    reports = []
    halted = {}
    for sample, route, expected_count in routes:
        platform = route["platform"]
        record = {"sample": sample, "platform": platform}
        if platform in halted:
            reports.append({**record, "outcome": "skipped", "reason": halted[platform],
                            "verified_messages": 0})
            continue
        started = monotonic()
        if platform == "chatgpt":
            result = read_chatgpt(route["url"], None, 0, PAGE_SIZE)
        else:
            result = read_claude(route["url"], snapshot, 0, PAGE_SIZE)
        checked = assess(result, route, snapshot, expected_count, require_both_roles)
        reports.append({**record, **checked, "elapsed_ms": round((monotonic() - started) * 1000)})
        if checked.get("reason") in WAIT_CONDITIONS:
            halted[platform] = checked["reason"]
    outcomes = {report["outcome"] for report in reports}
    overall = "failed" if "failed" in outcomes else "passed" if outcomes == {"passed"} else "incomplete"
    return {"mode": "offline_snapshot" if snapshot else "live_guest", "outcome": overall,
            "checks": reports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="Verify a saved Claude snapshot offline.")
    parser.add_argument("--expected-count", type=int, help="Expected message count for one supplied share.")
    parser.add_argument("urls", nargs="*", help="Public share URLs. Defaults to one control per platform.")
    args = parser.parse_args()
    if args.expected_count is not None and (args.expected_count < 1 or len(args.urls) != 1):
        parser.error("--expected-count requires a positive count and exactly one share URL.")
    cases = [(f"input-{i}", url, args.expected_count) for i, url in enumerate(args.urls, 1)]
    try:
        report = verify(cases or CONTROLS, args.snapshot, require_both_roles=not cases)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return {"passed": 0, "failed": 1, "incomplete": 2}[report["outcome"]]


if __name__ == "__main__":
    raise SystemExit(main())
