#!/usr/bin/env python3
"""Audit explicit citation mappings and source check inventory, offline."""
import argparse
import collections
import json
import os
import re
import stat
import sys

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 10000
MAX_CHECKS_PER_SOURCE = 64
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")
INVENTORIES = ("claims", "sources", "citations", "checks")


class Invalid(ValueError):
    pass


def unique_keys(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise Invalid("duplicate JSON key")
        obj[key] = value
    return obj


def invalid_number(_):
    raise Invalid("floating point or nonfinite JSON value is unsupported")


def integer(token):
    if len(token) > 20:
        raise Invalid("integer literal too long")
    return int(token)


def load(path):
    before = os.lstat(path)
    if not stat.S_ISREG(before.st_mode):
        raise Invalid("input must be a regular file, not a link or special file")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
                 | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as stream:
        now = os.fstat(stream.fileno())
        if not stat.S_ISREG(now.st_mode) or (now.st_dev, now.st_ino) != (
            before.st_dev, before.st_ino
        ):
            raise Invalid("input changed or is not regular")
        if now.st_size > MAX_BYTES:
            raise Invalid("input exceeds byte limit")
        raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise Invalid("input exceeds byte limit")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys,
                      parse_constant=invalid_number, parse_float=invalid_number,
                      parse_int=integer)


def shape(value, keys, label):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise Invalid(f"{label}: expected object with exact declared keys")


def ident(value, label):
    if not isinstance(value, str) or ID.fullmatch(value) is None:
        raise Invalid(f"{label}: expected a 1–80 character ASCII identifier")


def boolean(value, label):
    if type(value) is not bool:
        raise Invalid(f"{label}: expected boolean")


def check_list(value, label):
    if not isinstance(value, list) or len(value) > MAX_CHECKS_PER_SOURCE:
        raise Invalid(f"{label}: expected at most 64 check identifiers")
    for item in value:
        ident(item, label)
    if len(set(value)) != len(value):
        raise Invalid(f"{label}: repeated check declaration")


def validate(data):
    shape(data, {"schema_version", "scope_id", "complete", *INVENTORIES}, "manifest")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise Invalid("unsupported schema_version")
    ident(data["scope_id"], "scope_id")
    shape(data["complete"], INVENTORIES, "complete")
    for key in INVENTORIES:
        boolean(data["complete"][key], f"complete.{key}")
        if not isinstance(data[key], list) or len(data[key]) > MAX_ROWS:
            raise Invalid(f"{key}: expected at most {MAX_ROWS} records")
    if sum(len(data[k]) for k in INVENTORIES) > MAX_ROWS:
        raise Invalid("combined inventory exceeds 10000 records")
    for i, row in enumerate(data["claims"]):
        label = f"claims[{i}]"
        shape(row, ("claim_id", "paragraph_id", "citation_required"), label)
        ident(row["claim_id"], label)
        ident(row["paragraph_id"], label)
        boolean(row["citation_required"], label)
    declared_check_count = 0
    for i, row in enumerate(data["sources"]):
        label = f"sources[{i}]"
        shape(row, ("source_id", "required_checks", "optional_checks"), label)
        ident(row["source_id"], label)
        for key in ("required_checks", "optional_checks"):
            check_list(row[key], label + "." + key)
            declared_check_count += len(row[key])
        if set(row["required_checks"]) & set(row["optional_checks"]):
            raise Invalid(f"{label}: required and optional checks overlap")
    if declared_check_count > MAX_ROWS:
        raise Invalid("combined source check declarations exceed 10000")
    for i, row in enumerate(data["citations"]):
        label = f"citations[{i}]"
        shape(row, ("claim_id", "source_id"), label)
        ident(row["claim_id"], label)
        ident(row["source_id"], label)
    for i, row in enumerate(data["checks"]):
        label = f"checks[{i}]"
        shape(row, ("source_id", "check_id", "status"), label)
        ident(row["source_id"], label)
        ident(row["check_id"], label)
        if not isinstance(row["status"], str) or row["status"] not in (
            "pass", "fail", "not_run"
        ):
            raise Invalid(f"{label}: unsupported check status")


def audit(data):
    validate(data)
    complete = data["complete"]
    findings = []
    counts = collections.Counter()

    def record(severity, code, **context):
        counts[severity] += 1
        findings.append({"severity": severity, "code": code, **context})

    for key in INVENTORIES:
        if not complete[key]:
            record("review", "partial_inventory", inventory=key)
    if not data["claims"]:
        record("review", "empty_claim_inventory")

    def grouped(rows, keys, duplicate_code):
        groups = collections.defaultdict(list)
        for i, row in enumerate(rows):
            groups[tuple(row[k] for k in keys)].append((i, row))
        single = {}
        ambiguous = set()
        for key, entries in sorted(groups.items()):
            if len(entries) != 1:
                ambiguous.add(key)
                record("fail", duplicate_code, **dict(zip(keys, key)),
                       positions=[i for i, _ in entries])
            else:
                single[key] = entries[0][1]
        return single, ambiguous

    claims, ambiguous_claims = grouped(data["claims"], ("claim_id",), "duplicate_claim")
    sources, ambiguous_sources = grouped(data["sources"], ("source_id",), "duplicate_source")
    citations, ambiguous_citations = grouped(data["citations"], ("claim_id", "source_id"),
                                               "duplicate_citation")
    checks, ambiguous_checks = grouped(data["checks"], ("source_id", "check_id"),
                                       "duplicate_check_result")
    linked = collections.defaultdict(set)
    uncertain_links = set()
    cited_sources = set()
    accepted_checks = {}

    def endpoint(key, mapping, ambiguous, inventory, context):
        if key in mapping:
            return "known"
        if key in ambiguous:
            record("fail", "ambiguous_" + inventory[:-1] + "_reference", **context)
            return "ambiguous"
        if complete[inventory]:
            record("fail", "dangling_" + inventory[:-1] + "_reference", **context)
            return "missing"
        record("review", "unassessed_" + inventory[:-1] + "_reference", **context)
        return "unknown"

    for claim_id, source_id in sorted(citations):
        context = {"claim_id": claim_id, "source_id": source_id, "inventory": "citations"}
        c = endpoint((claim_id,), claims, ambiguous_claims, "claims", context)
        s = endpoint((source_id,), sources, ambiguous_sources, "sources", context)
        if c == s == "known":
            linked[claim_id].add(source_id)
            cited_sources.add(source_id)
        elif s in ("unknown", "ambiguous") and c == "known":
            uncertain_links.add(claim_id)
    uncertain_links.update(c for c, _ in ambiguous_citations if (c,) in claims)

    claim_results = []
    for (cid,), row in sorted(claims.items()):
        valid_sources = sorted(linked[cid])
        if valid_sources:
            status = "linked"
        elif not row["citation_required"]:
            status = "not_required"
        elif not complete["citations"] or cid in uncertain_links:
            status = "unassessed"
            record("review", "citation_unassessed", claim_id=cid,
                   paragraph_id=row["paragraph_id"])
        else:
            status = "missing"
            record("fail", "required_citation_missing", claim_id=cid,
                   paragraph_id=row["paragraph_id"])
        claim_results.append({"claim_id": cid, "paragraph_id": row["paragraph_id"],
                              "citation_required": row["citation_required"],
                              "status": status, "linked_sources": valid_sources})

    for sid, check_id in sorted(checks):
        context = {"source_id": sid, "check_id": check_id, "inventory": "checks"}
        if endpoint((sid,), sources, ambiguous_sources, "sources", context) != "known":
            continue
        row = sources[(sid,)]
        if check_id not in row["required_checks"] and check_id not in row["optional_checks"]:
            record("fail", "undeclared_source_check", **context)
        else:
            accepted_checks[(sid, check_id)] = checks[(sid, check_id)]["status"]

    source_results = []
    for (sid,), row in sorted(sources.items()):
        if sid not in cited_sources:
            if complete["claims"] and complete["citations"] and not ambiguous_citations:
                record("info", "source_without_resolved_citation", source_id=sid)
            else:
                record("info", "source_citation_use_unassessed", source_id=sid)
        for required, names in ((True, row["required_checks"]), (False, row["optional_checks"])):
            for check_id in sorted(names):
                context = {"source_id": sid, "check_id": check_id, "required": required}
                key = (sid, check_id)
                status = accepted_checks.get(key)
                if key in ambiguous_checks:
                    status = "ambiguous"
                    # Already a fail at the result-inventory level.
                elif status is None:
                    status = "missing" if complete["checks"] else "unassessed"
                    severity = ("fail" if status == "missing" else "review") if required else "info"
                    record(severity, "source_check_" + status, **context)
                elif status == "not_run":
                    record("review" if required else "info", "source_check_not_run", **context)
                elif status == "fail":
                    record("fail" if required else "review", "source_check_failed", **context)
                source_results.append({**context, "status": status})

    status = "fail" if counts["fail"] else "review" if counts["review"] else "pass"
    return {"schema_version": 1, "scope_id": data["scope_id"], "status": status,
            "complete": complete, "inventory_counts": {k: len(data[k]) for k in INVENTORIES},
            "resolved_citations": sum(map(len, linked.values())),
            "finding_counts": {key: counts[key] for key in ("fail", "review", "info")},
            "claim_results": claim_results, "source_check_results": source_results,
            "findings": findings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="local explicit citation inventory JSON")
    args = parser.parse_args()
    try:
        result = audit(load(args.manifest))
    except (Invalid, OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        error = str(exc) if isinstance(exc, Invalid) else type(exc).__name__
        print(json.dumps({"status": "invalid_input", "error": error}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True, indent=2))
    return {"pass": 0, "fail": 1, "review": 3}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
