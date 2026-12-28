# Source Citation Inventory Audit — Claude Code skill

A small offline gate for reviewing citations in an explicit document revision: detect missing or ambiguous claim-to-source mappings and source-check records without treating a citation as proof. It requires separately declared completeness for each inventory, so partial extraction cannot silently pass.

## Install

Copy `.claude/skills/source-citation-inventory-audit` into the matching project directory, or copy its skill directory into `~/.claude/skills/`. Invoke `/source-citation-inventory-audit` in Claude Code with the declared scope and inventory. See [official Claude Code skill documentation](https://code.claude.com/docs/en/skills). Requires Python 3.9+ (standard library only); no token, network, source download or document modification.

```sh
python3 .claude/skills/source-citation-inventory-audit/scripts/audit.py .claude/skills/source-citation-inventory-audit/fixtures/pass.json
python3 .claude/skills/source-citation-inventory-audit/scripts/audit.py .claude/skills/source-citation-inventory-audit/fixtures/fail.json
python3 .claude/skills/source-citation-inventory-audit/scripts/audit.py .claude/skills/source-citation-inventory-audit/fixtures/partial.json
python3 -m unittest discover -s tests -v
```

Expected synthetic results: PASS with 3 resolved citations and 1 informational optional check; FAIL with 5 definite findings and 1 resolved citation; REVIEW with 7 review findings, no definite errors, 0 resolved citations. Exit codes 0/1/3 respectively; malformed input exits 2. These are synthetic inventory examples, not actual document citations or verified source claims. See [manifest and limits](.claude/skills/source-citation-inventory-audit/references/manifest.md). Tests execute the actual CLI; live Claude Code invocation is not claimed.
