---
name: maa-project-create
description: 仅在明确要求创建新的 MaaFramework 项目、维护 create-maa-project 托管项目或比较脚手架和发布结构时使用。不对当前仓库重新初始化。
---

# Maa Project Create

遵循[项目规则](../../../AGENTS.md#everything-maa)。

MaaStarResonance 是现有项目，开发与发布以本仓工作流为准。其他项目的命令只适用于明确指定的目标。先按 `$maa-wiki` 确认框架和客户端兼容性。

## Develop locally and package for distribution

日常开发在工作区直接编辑、校验、运行和调试 Pipeline、资源及 Project Interface。Pipeline 编辑和调试可参考 MaaDebugger、`maa-support-extension` 和 MaaPipelineEditor，制作素材可参考 MFAToolsPlus，命令行检查可参考 `maafw-cli`。CMP 项目按已启用的工具运行 `pnpm check`，Agent 项目还可运行 `pnpm check:py`。工具入口见 [MaaFramework 开发工具](https://github.com/MaaXYZ/MaaFramework#开发工具)。

在面向用户分发时，才把预编译 UI、MaaFramework 运行库和项目资源一起打包。需要提前验证最终产物时，使用项目已有的打包测试工作流。为项目添加发布 CI、选用通用 UI 或排查包内文件时，先检查目标仓库的工作流和资源布局，再读 [桌面分发指南](references/desktop-release.md)。

按[本地来源核对](references/upstream-skill-discovery.md)确认运行时，参阅[命令和报告](references/cli-and-reports.md)。需要安装或下载时先停止，说明影响。

## Route the request

Choose the smallest operation that matches the user's intent:

| Intent | CLI arguments (after the base command) | Mutation |
| --- | --- | --- |
| Create a project | `<path> --yes --no-interactive` plus explicit creation options and `--report` | Yes |
| Check project health | `--doctor --report` | No |
| Change supported metadata | `--sync <target>` with the current target-specific flags and `--report`; e.g. `--sync version --version <version> --report` | Yes |
| Add Agent, resource pack, CI, or dev tooling | `--add <addon> --report` | Yes |
| Update schema, MaaFW, runtime, OCR, or dependencies | `--update <target> --report` | Yes |
| Inspect backups | `--list-backups --report` / `--show-backup <id> --report` | No |
| Restore a backup | `--restore <id> --dry-run --report`, then explicit confirmation before real restore | Yes, potentially destructive |
| Remove local cache | `--clean-cache --report` | Yes |

Use only the approved local CLI version and the authorized destination.

## Create workflow

1. Resolve the target directory and inspect whether it already exists. Do not use force flags or allow a non-Git non-empty directory without explicit user approval.
2. Collect the choices that materially affect the result:
   - project folder/path;
   - `pipeline` or `agent` template;
   - ASCII kebab-case slug and human display name when they differ;
   - controller targets (verify the current upstream options; examples: `Adb`, `Win32`, `MacOS`, `PlayCover`, `Gamepad`, `Linux`);
   - license;
   - add-ons and optional resource-pack slug;
   - whether the tool may initialize Git and create the initial commit.
3. Default to `pipeline` only when the user does not need Python custom logic. Choose `agent` when they ask for CustomAction, CustomRecognition, AgentServer, or Python business logic.
4. For a normal maintained repository, recommend `dev-tools` and `github`; do not silently add them when the user asked for a minimal resource-only project.
5. Require an ASCII kebab-case resource-pack slug whenever `resource-pack` is selected. Pass it as the positional slug after `--add resource-pack`, with `--label` for localized display text.
6. Call the CLI create command once with the resolved choices, `--yes --no-interactive`, explicit `--no-git` when automatic commits were not approved, and `--report`. Avoid a sequence of partially overlapping create calls.
7. Inspect the returned report before declaring success. Report written files, skipped files, pending actions, and suggested commands.
8. Run `--doctor --report` with the new project root as the working directory.
9. Offer a separate offline inventory with `$maa-project-init` if requested.

If the loaded upstream guidance says Git initialization and the initial commit are enabled by default, pass `--no-git` when the user has not accepted an automatic initial commit, and report the `git` field from the create report.

## Maintain an existing project

1. Confirm the target is a create-maa-project project by locating `maa-project.json`.
2. Run `--doctor --report` first. Use `doctor.checks[].summary` and `details`, not guesses, to identify scaffold or managed-file findings.
3. Prefer `sync`, `add`, or a specific `update` target over manual edits to tool-managed files. Migrate legacy schema v1 only with an explicit `sync config` request.
4. Never invent an `update all` operation. Use explicit update targets so pending actions and failures stay attributable.
5. Before restore, list backups, inspect the selected backup, run a dry-run preview, and obtain explicit confirmation when restoration can replace current work. Preserve both `backupId` and `preRestoreBackupId` in the result.

## Interpret reports

Treat the structured report as the source of truth:

- `ok: true` means the requested operation completed, but `pending` may still require follow-up.
- A doctor report with `ok: false` is a health finding, not proof that project creation failed.
- Show `pending[].command` and its reason. Execute it only when it is safe, in scope, and authorized.
- Read `doctor.checks`, `error.code`, `backupId`, `git`, and `logPath` as structured evidence. Do not infer a failure from human-readable stderr when stdout contains a report.
- Preserve the log path when reporting a failure.

## Safety boundaries

- Do not copy create-maa-project source or templates into Everything Maa. It remains an external AGPL runtime.
- Do not pass `--force`, `--allow-non-git-dir`, `--allow-pending-commit`, `--clear-stale-lock`, or restore operations by default. Use a protection-waiving flag only when the report asks for that exact flag and the user explicitly agrees.
- Do not hide downloads behind a dry-looking command. State when OCR models, runtimes, or dependencies may be fetched.
- Do not claim the project is ready while doctor findings or pending actions remain unexplained.
- Do not commit, push, publish, or create remote repositories unless the user requested those actions.
