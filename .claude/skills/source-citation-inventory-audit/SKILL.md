---
name: source-citation-inventory-audit
description: Audit whether an explicitly supplied document claim inventory links to declared source IDs and whether required source review checks are recorded. Use for citation tracking, missing references and partial extraction review, not source authenticity, fact verification, browsing or document editing.
---

# Audit a citation inventory

Work on a specific declared document scope or revision. Keep citations, claim IDs and source-check results separate: a claim can have a valid mapping while the corresponding source still needs review. A recorded check is not proof that it was performed or that the source supports the claim.

1. Read [the manifest contract](references/manifest.md). Use only data the user supplied or authorized; identify otherwise omitted claim, source, citation or check inventory independently and mark that inventory incomplete. Do not browse, open source paths, infer an underlying claim, invent a citation or fabricate a check result.
2. Prepare a local JSON manifest with anonymized stable claim, paragraph, source and check IDs. A repeated claim-to-source link is one mapping; do not use repeated occurrences as multiple independent sources. Declare which claims require citations and which source-review checks are required versus optional. Preserve source records and original document content.
3. Run `python3 .claude/skills/source-citation-inventory-audit/scripts/audit.py MANIFEST.json` from the project containing the skill, or the corresponding installed path. The helper only reads the selected manifest; it never opens document content, citation URLs, evidence files or remote services.
4. Interpret exit 0 as complete **declared inventory** passing; exit 1 as definite findings; exit 2 as malformed input; exit 3 as review needed. Incomplete inventories cannot pass. Review missing citations, dangling/ambiguous references, duplicate mappings, missing mandatory check results, and optional failed checks. Do not convert “not_run” into pass or treat missing optional items as mandatory failures.
5. Report counts, affected IDs and remaining uncertainty. Distinguish a complete mapping from evidence quality, quote accuracy, citation style, peer review and factual validity. Do not silently modify the document or fill missing sources.

See [synthetic examples](fixtures/pass.json), [definite findings](fixtures/fail.json) and [partial inventory](fixtures/partial.json) if a worked example would help.
