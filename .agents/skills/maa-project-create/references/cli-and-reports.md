# CLI and report contract

按[本地来源核对](upstream-skill-discovery.md)确认已审版本，查看 `create-maa-project --cli-version` 和 `create-maa-project --help`，不使用动态安装器。

The upstream Skill or README and `--help` define the command contract. Use `--report` for non-interactive agent use unless the operation is only version or help discovery. Add `--yes --no-interactive` and explicit choices only to create; maintenance uses one mode per invocation and `--report`. Preserve `CREATE_MAA_PROJECT_AUTO_UPDATE=0` if set for an offline or reproducible run.

## Create and maintenance routing

Use the smallest operation named by the current upstream contract. Set the process working directory to the target project for maintenance commands. Do not chain partial create operations, invent an update-all operation, or substitute remembered 3.x examples for the current help surface.

Before restore, list backups, inspect the selected backup, run a dry-run preview when available, and obtain explicit confirmation when restoration can replace current work.

## Report fields

When the current contract provides a JSON report, read the structured document rather than human-readable stderr. Preserve command results, pending actions, doctor checks, backup identifiers, Git decisions, log paths, and structured errors verbatim enough for the user to audit the operation.

Do not parse human-readable stderr as the primary result when a JSON report exists.
