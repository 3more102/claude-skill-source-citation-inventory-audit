import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".claude/skills/source-citation-inventory-audit"
SCRIPT = SKILL / "scripts/audit.py"


def fixture(name="pass"):
    return json.loads((SKILL / "fixtures" / (name + ".json")).read_text())


class TestCLI(unittest.TestCase):
    def raw(self, raw):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "manifest.json"
            path.write_bytes(raw)
            result = subprocess.run([sys.executable, str(SCRIPT), str(path)],
                                    capture_output=True, timeout=5)
            self.assertEqual(path.read_bytes(), raw)
            self.assertFalse(result.stderr, result.stderr.decode())
            return result.returncode, json.loads(result.stdout)

    def run_manifest(self, manifest, expected=None):
        code, report = self.raw(json.dumps(manifest).encode())
        if expected is not None:
            self.assertEqual(report["status"], expected, report)
            self.assertEqual(code, {"pass": 0, "fail": 1, "review": 3, "invalid_input": 2}[expected])
        return report

    def codes(self, report):
        return {row["code"] for row in report["findings"]}

    def test_pass_demo(self):
        r = self.run_manifest(fixture(), "pass")
        self.assertEqual(r["resolved_citations"], 3)
        self.assertEqual(r["finding_counts"], {"fail": 0, "info": 1, "review": 0})
        self.assertEqual([c["status"] for c in r["claim_results"]],
                         ["linked", "linked", "not_required"])

    def test_failure_demo(self):
        r = self.run_manifest(fixture("fail"), "fail")
        self.assertEqual(r["resolved_citations"], 1)
        self.assertEqual(r["finding_counts"]["fail"], 5)
        self.assertIn("duplicate_citation", self.codes(r))
        self.assertIn("dangling_source_reference", self.codes(r))
        self.assertIn("source_check_failed", self.codes(r))

    def test_partial_demo(self):
        r = self.run_manifest(fixture("partial"), "review")
        self.assertEqual(r["resolved_citations"], 0)
        self.assertEqual(r["finding_counts"], {"fail": 0, "info": 1, "review": 7})
        self.assertEqual([c["status"] for c in r["claim_results"]],
                         ["unassessed", "unassessed"])

    def test_missing_citation_complete(self):
        d = fixture()
        d["citations"] = d["citations"][1:]
        r = self.run_manifest(d, "fail")
        self.assertIn("required_citation_missing", self.codes(r))
        self.assertEqual(r["claim_results"][0]["status"], "missing")

    def test_missing_citation_partial(self):
        d = fixture()
        d["complete"]["citations"] = False
        d["citations"] = d["citations"][1:]
        r = self.run_manifest(d, "review")
        self.assertEqual(r["claim_results"][0]["status"], "unassessed")

    def test_second_source_still_resolves(self):
        d = fixture()
        d["citations"].append(d["citations"][1].copy())
        r = self.run_manifest(d, "fail")
        self.assertEqual(r["claim_results"][1]["linked_sources"], ["S2"])
        self.assertEqual(r["resolved_citations"], 2)

    def test_duplicate_claim_excluded(self):
        d = fixture()
        d["claims"].append(d["claims"][0].copy())
        r = self.run_manifest(d, "fail")
        self.assertIn("ambiguous_claim_reference", self.codes(r))
        self.assertNotIn("C1", {c["claim_id"] for c in r["claim_results"]})
        self.assertEqual(r["resolved_citations"], 2)

    def test_duplicate_source_excluded(self):
        d = fixture()
        d["sources"].append(d["sources"][0].copy())
        r = self.run_manifest(d, "fail")
        self.assertIn("ambiguous_source_reference", self.codes(r))
        self.assertEqual(r["resolved_citations"], 1)
        self.assertEqual(r["claim_results"][0]["status"], "unassessed")
        self.assertNotIn("S1", {c["source_id"] for c in r["source_check_results"]})

    def test_duplicate_checks_excluded(self):
        d = fixture()
        d["checks"].append(dict(d["checks"][0], status="fail"))
        r = self.run_manifest(d, "fail")
        self.assertIn("duplicate_check_result", self.codes(r))
        self.assertEqual(next(x["status"] for x in r["source_check_results"]
                              if x["check_id"] == "locator_review"), "ambiguous")

    def test_dangling_claim_complete(self):
        d = fixture()
        d["citations"].append({"claim_id": "unknown", "source_id": "S1"})
        self.assertIn("dangling_claim_reference", self.codes(self.run_manifest(d, "fail")))

    def test_unknown_claim_partial(self):
        d = fixture()
        d["complete"]["claims"] = False
        d["citations"].append({"claim_id": "unknown", "source_id": "S1"})
        self.assertIn("unassessed_claim_reference", self.codes(self.run_manifest(d, "review")))

    def test_dangling_source_complete(self):
        d = fixture()
        d["citations"].append({"claim_id": "C1", "source_id": "unknown"})
        self.assertIn("dangling_source_reference", self.codes(self.run_manifest(d, "fail")))

    def test_unknown_source_partial(self):
        d = fixture()
        d["complete"]["sources"] = False
        d["citations"].append({"claim_id": "C1", "source_id": "unknown"})
        self.assertIn("unassessed_source_reference", self.codes(self.run_manifest(d, "review")))

    def test_check_unknown_source_complete(self):
        d = fixture()
        d["checks"].append({"source_id": "S9", "check_id": "check", "status": "pass"})
        self.assertIn("dangling_source_reference", self.codes(self.run_manifest(d, "fail")))

    def test_check_unknown_source_partial(self):
        d = fixture()
        d["complete"]["sources"] = False
        d["checks"].append({"source_id": "S9", "check_id": "check", "status": "pass"})
        self.assertIn("unassessed_source_reference", self.codes(self.run_manifest(d, "review")))

    def test_undeclared_check_fails_even_partial(self):
        d = fixture()
        d["complete"]["checks"] = False
        d["checks"].append({"source_id": "S1", "check_id": "check", "status": "pass"})
        self.assertIn("undeclared_source_check", self.codes(self.run_manifest(d, "fail")))

    def test_required_check_missing(self):
        d = fixture()
        d["checks"] = d["checks"][1:]
        self.assertIn("source_check_missing", self.codes(self.run_manifest(d, "fail")))

    def test_required_check_unassessed(self):
        d = fixture()
        d["complete"]["checks"] = False
        d["checks"] = d["checks"][1:]
        self.assertIn("source_check_unassessed", self.codes(self.run_manifest(d, "review")))

    def test_required_check_not_run(self):
        d = fixture()
        d["checks"][0]["status"] = "not_run"
        self.assertIn("source_check_not_run", self.codes(self.run_manifest(d, "review")))

    def test_required_check_fail_and_linked(self):
        d = fixture()
        d["checks"][0]["status"] = "fail"
        r = self.run_manifest(d, "fail")
        self.assertEqual(r["claim_results"][0]["status"], "linked")
        self.assertIn("source_check_failed", self.codes(r))

    def test_optional_failed_requires_review(self):
        d = fixture()
        d["checks"].append({"source_id": "S1", "check_id": "edition_review", "status": "fail"})
        r = self.run_manifest(d, "review")
        self.assertEqual(r["finding_counts"]["review"], 1)

    def test_optional_not_run_informational(self):
        d = fixture()
        d["checks"].append({"source_id": "S1", "check_id": "edition_review", "status": "not_run"})
        r = self.run_manifest(d, "pass")
        self.assertIn("source_check_not_run", self.codes(r))

    def test_unused_source_info_and_mandatory_checks(self):
        d = fixture()
        d["sources"].append({"source_id": "S9", "required_checks": ["locator"], "optional_checks": []})
        r = self.run_manifest(d, "fail")
        self.assertIn("source_without_resolved_citation", self.codes(r))
        self.assertIn("source_check_missing", self.codes(r))

    def test_empty_scope_review(self):
        d = fixture()
        for key in ("claims", "sources", "citations", "checks"):
            d[key] = []
        self.assertIn("empty_claim_inventory", self.codes(self.run_manifest(d, "review")))

    def test_partial_any_inventory_blocks_pass(self):
        for key in ("claims", "sources", "citations", "checks"):
            with self.subTest(key=key):
                d = fixture()
                d["complete"][key] = False
                self.run_manifest(d, "review")

    def test_deterministic_unique_inventory_order(self):
        d = fixture()
        r = self.run_manifest(d, "pass")
        for key in ("claims", "sources", "citations", "checks"):
            d[key].reverse()
        self.assertEqual(r, self.run_manifest(d, "pass"))

    def test_seeded_independent_oracle(self):
        rng = random.Random(20261228)
        for iteration in range(24):
            with self.subTest(iteration=iteration):
                d = {"schema_version": 1, "scope_id": "synthetic",
                     "complete": {k: rng.choice([True, False]) for k in
                                  ("claims", "sources", "citations", "checks")},
                     "claims": [], "sources": [], "citations": [], "checks": []}
                cs = [f"C{i}" for i in range(7)]
                ss = [f"S{i}" for i in range(5)]
                required = {c for c in cs if rng.randrange(3)}
                links = {(c, s) for c in cs for s in ss if rng.randrange(6) == 0}
                check_status = {(s, k): rng.choice([None, "pass", "fail", "not_run"])
                                for s in ss for k in ("req", "opt")}
                for i, c in enumerate(cs):
                    d["claims"].append({"claim_id": c, "paragraph_id": f"P{i // 2}",
                                        "citation_required": c in required})
                for s in ss:
                    d["sources"].append({"source_id": s, "required_checks": ["req"],
                                         "optional_checks": ["opt"]})
                d["citations"] = [{"claim_id": c, "source_id": s} for c, s in sorted(links)]
                d["checks"] = [{"source_id": s, "check_id": k, "status": v}
                               for (s, k), v in check_status.items() if v is not None]
                for key in ("claims", "sources", "citations", "checks"):
                    rng.shuffle(d[key])
                # Independent reference uses sets of missing required claim IDs
                # and missing/failed source-check tuples, not helper's traversal.
                missing_claims = required - {c for c, _ in links}
                failed_required = {s for s in ss if check_status[(s, "req")] == "fail"}
                missing_required = {s for s in ss if check_status[(s, "req")] is None}
                fail = bool(failed_required or d["complete"]["checks"] and missing_required
                            or d["complete"]["citations"] and missing_claims)
                review = not all(d["complete"].values()) or any(
                    check_status[(s, "req")] == "not_run" or check_status[(s, "opt")] == "fail"
                    for s in ss)
                status = "fail" if fail else "review" if review else "pass"
                r = self.run_manifest(d, status)
                self.assertEqual(r["resolved_citations"], len(links))
                for claim in r["claim_results"]:
                    c = claim["claim_id"]
                    observed = {s for q, s in links if q == c}
                    expected = ("linked" if observed else "not_required" if c not in required
                                else "missing" if d["complete"]["citations"] else "unassessed")
                    self.assertEqual(claim["status"], expected)
                    self.assertEqual(set(claim["linked_sources"]), observed)
                for check in r["source_check_results"]:
                    v = check_status[(check["source_id"], check["check_id"])]
                    self.assertEqual(check["status"], v or (
                        "missing" if d["complete"]["checks"] else "unassessed"))

    def test_duplicate_json_keys_invalid(self):
        self.assertEqual(self.raw(b'{"schema_version":1,"schema_version":1}')[0], 2)

    def test_nonfinite_and_float_invalid(self):
        for token in (b"NaN", b"Infinity", b"-Infinity", b"1.0"):
            with self.subTest(token=token):
                self.assertEqual(self.raw(b'{"schema_version":' + token + b'}')[0], 2)

    def test_version_not_bool(self):
        d = fixture()
        d["schema_version"] = True
        self.run_manifest(d, "invalid_input")

    def test_context_version_missing(self):
        d = fixture()
        del d["scope_id"]
        self.run_manifest(d, "invalid_input")

    def test_bad_identifier(self):
        d = fixture()
        d["claims"][0]["claim_id"] = "../private/file"
        self.run_manifest(d, "invalid_input")

    def test_invalid_unicode_identifier(self):
        d = fixture()
        d["scope_id"] = "\ud800"
        self.run_manifest(d, "invalid_input")

    def test_unknown_field(self):
        d = fixture()
        d["sources"][0]["url"] = "https://example.org/never-fetched"
        self.run_manifest(d, "invalid_input")

    def test_claim_requirement_not_boolean(self):
        d = fixture()
        d["claims"][0]["citation_required"] = 1
        self.run_manifest(d, "invalid_input")

    def test_inventory_flag_not_boolean(self):
        d = fixture()
        d["complete"]["checks"] = "yes"
        self.run_manifest(d, "invalid_input")

    def test_missing_inventory_key(self):
        d = fixture()
        del d["complete"]["checks"]
        self.run_manifest(d, "invalid_input")

    def test_status_must_be_explicit(self):
        d = fixture()
        d["checks"][0]["status"] = "unknown"
        self.run_manifest(d, "invalid_input")

    def test_status_wrong_type(self):
        d = fixture()
        d["checks"][0]["status"] = []
        self.run_manifest(d, "invalid_input")

    def test_check_lists_disjoint(self):
        d = fixture()
        d["sources"][0]["optional_checks"] = d["sources"][0]["required_checks"][:]
        self.run_manifest(d, "invalid_input")

    def test_repeated_declaration_invalid(self):
        d = fixture()
        d["sources"][0]["required_checks"] *= 2
        self.run_manifest(d, "invalid_input")

    def test_max_checks_per_source(self):
        d = fixture()
        d["sources"][0]["required_checks"] = [f"R{i}" for i in range(65)]
        self.run_manifest(d, "invalid_input")

    def test_combined_row_limit(self):
        d = fixture()
        d["citations"] = [d["citations"][0]] * 10000
        self.run_manifest(d, "invalid_input")

    def test_combined_check_declarations_limit(self):
        d = fixture()
        d["sources"] = [{"source_id": f"S{i}",
                         "required_checks": [f"R{k}" for k in range(64)],
                         "optional_checks": []} for i in range(160)]
        self.run_manifest(d, "invalid_input")

    def test_long_file_invalid(self):
        self.assertEqual(self.raw(b" " * (2 * 1024 * 1024 + 1))[0], 2)

    def test_bad_utf8(self):
        self.assertEqual(self.raw(b"\xff")[0], 2)

    def test_invalid_json(self):
        self.assertEqual(self.raw(b'{"scope_id":')[0], 2)

    def test_recursion_limit(self):
        self.assertEqual(self.raw(b"[" * 3000 + b"0" + b"]" * 3000)[0], 2)

    def test_directory_invalid(self):
        with tempfile.TemporaryDirectory() as temp:
            result = subprocess.run([sys.executable, str(SCRIPT), temp], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 2)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO")
    def test_fifo_invalid(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "pipe"
            os.mkfifo(path)
            result = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 2)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlink API")
    def test_symlink_invalid(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "link"
            try:
                path.symlink_to(SKILL / "fixtures/pass.json")
            except OSError:
                self.skipTest("symlinks unavailable")
            result = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 2)

    def test_frontmatter(self):
        lines = (SKILL / "SKILL.md").read_text().splitlines()
        self.assertEqual(lines[0], "---")
        self.assertEqual(lines[1], f"name: {SKILL.name}")
        self.assertTrue(lines[2].startswith("description: "))
        self.assertEqual(lines[3], "---")


if __name__ == "__main__":
    unittest.main()
