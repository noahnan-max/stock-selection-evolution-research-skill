# Upload Manifest

This directory is the SkillHub upload package for the stock-selection evolution research skill.

## Included

- `SKILL.md`: full Markdown Agent Skill entrypoint.
- `README.md`: clean-room replication project overview.
- `docs/`: problem statement, original clean-room skill note, research mechanism, validation summary, and data backfill status.
- `configs/`: baseline and all-A pilot strategy configuration files.
- `data-contracts/`: canonical input contract for replication data.
- `scripts/`: Python implementation files for snapshot building, feature cache construction, strategy generation, backtesting, version evolution, and shared replication logic.
- `reference_claims.json`: structured public-claim reference used by the replication workflow.
- `result/`: text-only run artifacts, including metrics, equity curves, positions, validation reports, candidate configs, candidate results, and evolution ledgers.

## Excluded

- Binary or image files, including `*.png`, `*.jpg`, `*.jpeg`, `*.gif`, `*.webp`, `*.svg`, `*.pdf`, and archives. SkillHub upload validation rejects these file types.
- Social-media card images and rendering assets from the Xiaohongshu content package.
- Local system files such as `.DS_Store`.
- Raw private data source credentials, API tokens, cookies, and local machine secrets.

## Boundary

This Skill is for research replication, workflow auditing, and educational backtesting. It is not investment advice, does not recommend buying or selling securities, and does not promise future returns.
