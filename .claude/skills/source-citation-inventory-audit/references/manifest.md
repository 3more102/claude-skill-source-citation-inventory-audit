# Explicit citation inventory, version 1

The CLI reads one regular UTF-8 JSON file, maximum 2 MiB and 10,000 total inventory rows. Each source can declare at most 64 required and 64 optional checks; the total check declarations also cannot exceed 10,000. All objects have exactly the listed keys. IDs are case-sensitive ASCII `[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}`. They are anonymized labels, never paths or URLs. The parser rejects duplicate JSON keys, nonfinite/float values, malformed UTF-8, unsupported types/keys, links and special files; it is not a filesystem sandbox.

Root fields:

- `schema_version`: integer `1` (not boolean).
- `scope_id`: stable label for one document/revision and extraction boundary.
- `complete`: object with booleans `claims`, `sources`, `citations` and `checks`. Each states whether that inventory is fully represented for the declared scope, not the whole document or the truth of its contents. Missing rows are definite only when the relevant inventory is complete. Any partial inventory prevents PASS.
- `claims`: objects `{claim_id, paragraph_id, citation_required}`. Global claim IDs should be unique; many claims may share a paragraph. `citation_required` is boolean and must be explicitly decided by the user/reviewer.
- `sources`: objects `{source_id, required_checks, optional_checks}`. Source IDs should be unique. The two lists of check IDs are explicit and must be unique and disjoint. Each declared source is checked regardless of citation use. Declare no check if none is relevant; do not assume implicit bibliographic rules.
- `citations`: objects `{claim_id, source_id}`. One unique relation per pair. Multiple appearances of the same citation within a claim still represent a single relation. A claim can link to many distinct sources.
- `checks`: objects `{source_id, check_id, status}` where `status` is exactly `pass`, `fail` or `not_run`, representing a recorded external review, not verified evidence.

## Evaluation

Duplicate claim/source declarations and duplicate citation/check pair rows are definite failures even in partial inventories; all ambiguous records are excluded from matching. A unique relation with both endpoints uniquely declared is resolved. An unknown endpoint is a dangling failure only if its matching inventory is complete, otherwise unassessed; an ambiguous endpoint fails. A required claim with no usable citation is missing when citation inventory is complete and no ambiguous/unknown candidate obscures that judgment, otherwise unassessed. An optional claim with no resolved citation is `not_required`. A `linked` claim is **not** necessarily supported by evidence.

A check with unique known source but undeclared check ID fails. Required checks with a definite missing row or recorded `fail` fail; missing rows in a partial check inventory or explicit `not_run` require review. Optional checks missing or `not_run` are informational; a recorded optional `fail` requires review. A duplicated check is ambiguous and fails as an inventory defect. Information on uncited sources means no **resolved** mapping was observed (or use is unassessed when the extract is partial); it does not prove the source is irrelevant. The helper does not classify which claims should require evidence or whether a source is authoritative.

Output is deterministic JSON with scope, inventory and finding counts, sorted claim/source results and findings. IDs and zero-based row positions can identify declared records. Review outputs before sharing even though raw document text and actual source URLs are absent. Exit `0` = pass (`info` findings allowed), `1` = fail (definite defect takes precedence over review), `2` = invalid_input, `3` = review (partial, unassessed or optional failure). Empty claim inventory is review, not vacuous success. No check on actual source content or external state is performed. Do not infer source authenticity, citation appropriateness, full document extraction, scientific correctness, journal acceptance or actual review completion.
