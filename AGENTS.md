# Repository Guidelines

## Project Overview

MaaStarResonance uses MaaFramework for image-based automation in 星痕共鸣. Windows uses MFAAvalonia by default;
MXU is a separate, manual-download Windows package. Both target MuMu over ADB. Android packages use MaaFwApp.
Docusaurus and React are for the documentation site only.

Communicate in Simplified Chinese. Keep this guide in English. Preserve Chinese game labels, node names and file paths exactly as used in the repository.

## Reference Sources

- Prefer a local [MaaFramework](https://github.com/MaaXYZ/MaaFramework) checkout. Read docs and source at the target build's tag with `git -C <checkout> show <tag>:<path>` without switching branches. If the checkout or tag is missing, use that tag on GitHub, not a stale local snapshot or the default branch.
- Under `docs/zh_cn/` in MaaFramework, see section 3.1 for Pipeline and 3.3 for Project Interface V2 (`assets/interface.json`). The framework release, PI specification revision and `interface_version` are separate. Check client support before using a new field.
- For desktop behavior, check [MFAAvalonia](https://github.com/MaaXYZ/MFAAvalonia) at the tag in `.github/workflows/install.yml`. CI overrides the native runtime; local packaging uses `scripts/build_all_platforms.py`. Check the runtime actually shipped, not just the GUI's upstream dependency. For Android, use the revisions in `android/build-config.json`.
- Use [M9A](https://github.com/MAA1999/M9A) as a community example for resource layout, Agent setup and package checks, not as a protocol specification.
- In a shared workspace, optionally consult `../.agents/docs/README.md` to locate relevant references (e.g. `Auto/` for game interactions and OCR). A standalone checkout needs no parent configuration or sibling repositories. Treat external checkouts as read-only unless explicitly authorized.
- When planning a release or changing framework-dependent behavior, compare the pins with [upstream releases](https://github.com/MaaXYZ/MaaFramework/releases), including pre-releases. If behind, assess migration requirements and compatibility across Pipeline, Python Agent, desktop and Android before recommending an upgrade. Do not silently change pins or treat upstream support as a verified project result.

## Architecture & Data Flow

```mermaid
flowchart LR
    PI["assets/interface.json"] --> Client["MFAAvalonia / debug client"]
    Client --> FW["MaaFW: Pipeline, templates, OCR"]
    FW --> Device["ADB / MuMu"]
    Client --> Agent["agent/main.py / AgentServer"]
    FW <-->|Custom callbacks| Agent
```

- `assets/interface.json` declares controllers, task entries, options and Agent startup. It loads `assets/resource/base/`.
- Use Pipeline for recognition parameters, templates, OCR, colors, ROIs, basic actions and straightforward transitions. It can run without Python. `next` selects the first candidate whose own recognition matches; use `on_error` for errors.
- Use the Python Agent when a task needs complex state, coordinated retries, cooldowns, timeouts or shared orchestration. Keep recognition defaults in Pipeline; use `pipeline_override` for runtime adjustments rather than duplicating configuration in Python.
- `agent/main.py` imports modules via `agent/module_loader.py` to register decorated actions and recognizers, then loads plugins and starts IPC. New subpackages need `__init__.py`; the loader skips underscore-prefixed modules.
- `agent/plugin_loader.py` and `agent/plugin_registry.py` manage sideloaded plugins. They share the Agent process and interpreter with their dependencies. There is no sandbox; never auto-load untrusted plugins.

## Key Directories

| Path | Scope |
| --- | --- |
| `agent/custom/` | Custom actions, recognizers and workflows. Look for reusable operations in `general/` before adding task-specific code. |
| `agent/attach/`, `agent/utils/`, `agent/constant/` | Parameter readers, utilities and static game data. Some constants read adjacent JSON at import time. |
| `assets/resource/base/` | Edit `pipeline/`, `image/` and `model/ocr/` at the source, not in packaged copies. |
| `docs/`, `src/`, `static/` | Chinese documentation, React pages/CSS and site assets. Python logic does not live in `src/`. |
| `scripts/`, `.github/workflows/` | Setup, checks, packaging and CI. Scripts may download, overwrite or clean files; inspect side effects first. |
| `android/` | MaaFwApp build scripts, patches, `build-config.json` and Android-only `requirements.txt`. Keep the framework pin aligned with `pyproject.toml`. |
| `.github/changelog/` | Release author mappings, their schema and the tracked PR author cache. The release workflow writes the cache back with `CHANGELOG.md`. |
| `.vscode/` | Editor settings, extension recommendations and debug profiles only. Build and release scripts must not depend on this directory. |

`deps/` and `MFA/` contain external SDK/UI components. `install/` is an assembly directory. Root `resource/` holds packaging dependencies such as wheels and embedded Python. Do not scan `releases/` outside build tasks or read `stash/` unless explicitly requested.

## Parallel Development

- The integration owner assigns a common base commit, one writer per shared contract or code region, and acceptance
  criteria. Run independent work in isolated checkouts. Coordinate changes to PI names, Agent arguments, package paths
  and workflow artifact names with their consumers first.
- Keep desktop builds in independent checkouts. The local builder replaces staging for the chosen tag, client and
  architecture. Direct `scripts/install.py` calls target `install/`. Share only immutable inputs, not writable staging,
  download destinations, client configs or runtime validation copies.
- Reserve a MuMu instance and account before testing. Verify the ADB address and screenshot, use one controlling client
  per instance, and never reset shared ADB to recover one test. Missing hardware blocks only checks that need it.
- Return base and delivery commits, checks, artifact locations and unverified cases. The integration owner coordinates
  independent review, integration and joint checks on the same revision. Local success does not authorize publication
  or changes to update channels.
- See the [MXU issue set](.github/mxu-integration.md) for ownership and remaining checks. Only publish the complete
  `-MFAA.zip` and `-MXU.zip` pairs, never preview ZIPs. Check the draft's REST asset order: older MFA clients select
  the first matching architecture. Keep MXU out of the production update channels, including MirrorChyan.

## Development Commands

Run from the repository root. See [Quick start](docs/开发者文档/content/快速开始.md) for SDK, submodule and OCR setup.

| Command | Purpose and limits |
| --- | --- |
| `uv sync --locked` | Sync `.venv` without rewriting the lockfile. |
| `git submodule update --init --recursive` | Fetch shared resources including OCR. |
| `uv run python scripts/init_develop_environment.py` | Check SDK/submodules and copy Chinese OCR models on first setup. Does not refresh an existing model directory. |
| `uv run --locked python scripts/check_resource.py assets/resource/base` | Check resource loading only, not recognition, registration or task execution. |
| `uv tool install prek` | Install the Git hook runner outside `.venv`. Keep it out of `[project].dependencies`, which feeds Windows wheel downloads. |
| `prek install` | Install hooks from `.pre-commit-config.yaml` in this checkout, including when migrating from pre-commit. |
| `prek run --files <paths>` | Check changed files. Python, Markdown and PNG hooks may rewrite them. Reserve `--all-files` for intentional repository-wide checks. |
| `npm ci` | Install site and development dependencies from `package-lock.json`. |
| `npm run maa:check` | Diagnose the PI and Pipeline using the project-local `@nekosu/maa-tools`. Does not test recognition. |
| `npm run maa:test` | Check built-in recognitions against saved images in `tests/recognition/`. Use `npm run --silent maa:test "--" --json` for machine output. No device or Python Agent. |
| `npm start` | Start the documentation development server. |
| `npm run docs:check` | Build Docusaurus and check links. Same as `npm run build`; produces build artifacts. |
| `npm run serve` | Preview the built site. |

See [local packaging and CI](docs/开发者文档/content/开发随笔.md#本地打包与-ci-边界) for assembly commands and cleanup side effects. Local packaging differs from CI and from building MaaFramework with CMake.

For game tasks, have MFAAvalonia or Maa Pipeline Support load `assets/interface.json`, connect to MuMu and select the task. Do not run `agent/main.py` as a standalone app or health check: the client must provide an IPC identifier.

## Code Conventions & Common Patterns

- **Contracts:** Edit `assets/**/*.json` as JSONC and preserve the surrounding protocol structure. Trace node names, task entries, options, overrides, registration names and Python string references across files. Update all callers together when renaming.
- **Parameters:** Use `Context` and `RunArg`. Reuse `CustomActionParam` for action-local parameters and decorated `agent/attach/` readers for shared settings. `attach` is optional. Decorators implement readers whose bodies contain only a docstring or `...`; these are not stubs. Keep a single source of truth; do not introduce a separate configuration layer or DI container.
- **Frames:** Reuse one screenshot for related checks of the same state. After a click, wait or transition, capture again before making a new decision. For revocable prompts, recheck after the required delay and use the fresh match for the click. Never act on a stale box.
- **Execution:** Follow synchronous callbacks and `post_*().wait()`. Keep mutable state per task and reset it on each `run`. Use `time.monotonic()` for elapsed time. Check `context.tasker.stopping` in long loops, after waits and before new input. Release held inputs on exit. Log via `agent.logger.logger` and report failure according to the callback contract, not just in logs.
- **Python:** Use four spaces, type hints, absolute imports, `snake_case` functions/variables and `PascalCase` classes. Ruff reads `pyproject.toml` (Python 3.12, 120 columns); Pylance handles type checking. Run `prek run --files <changed Python paths>` to lint, sort imports and format. Review unused imports for registration side effects before removing them.
- **Formatting:** Follow `.prettierrc` for JSON, YAML and array wrapping. Avoid repository-wide reformatting.
- **Site content:** Preserve front matter, Chinese prose, language-tagged code blocks and relative links. Update sidebars, entry pages and homepage references when moving pages.

## Task References

Read the applicable local skill before working, even if the client does not auto-discover it. For feature work involving image validation, use the development skill first and the Maa Crop skill for recognition checks. For image-only tasks, go straight to Maa Crop. Use the specialists below only for the relevant part of the task, not as a mandatory sequence.

| Task | Reference |
| --- | --- |
| Implement, modify, migrate or review Pipeline and Python Agent features, task entries and options | [Feature development skill](.agents/skills/maa-feature-development/SKILL.md) |
| VS Code screenshots, history, ROI, color sampling, OCR, green masks and recognition tests | [Maa Crop skill](.agents/skills/maa-crop-replay/SKILL.md) |
| Define a multi-screen workflow when its start, finish or safety limits are unclear | [Workflow design](.agents/skills/maa-workflow-build/SKILL.md) |
| Verify framework protocol, schema, binding or event behavior at the target revision | [Versioned sources](.agents/skills/maa-wiki/SKILL.md) |
| Inspect controllers, resource groups, imports and client support in PI V2 | [Interface guide](.agents/skills/maa-interface-guide/SKILL.md) |
| Design node transitions, recognition and actions | [Pipeline guide](.agents/skills/maa-pipeline-guide/SKILL.md) |
| Generate an OCR snippet or compare ROI expansions on an observed frame | [Offline generators](.agents/skills/maa-pipeline-generate/SKILL.md) |
| Wire task options through overrides to the actual reader | [Option wiring](.agents/skills/maa-pipeline-option/SKILL.md) |
| Choose checks for changed nodes, callbacks, callers and stop paths | [Pipeline testing](.agents/skills/maa-pipeline-testing/SKILL.md) |
| Map node reachability, external entries and shared callers | [Pipeline graph](.agents/skills/maa-pipeline-graph/SKILL.md) |
| Trace a behavior change across commits or releases | [Pipeline history](.agents/skills/maa-pipeline-history-audit/SKILL.md) |
| Correlate an observed failure with logs, runtime and source | [Failure diagnosis](.agents/skills/maa-diagnose/SKILL.md) |
| Inventory an existing project on request, without starting the Agent | [Offline index](.agents/skills/maa-project-init/SKILL.md) |
| Explicitly requested `maafw-cli` operations | [CLI contract](.agents/skills/maa-cli-operate/SKILL.md) |
| Explicitly requested scaffolding or maintenance of a `create-maa-project` project, not initialization of this checkout | [Scaffolding](.agents/skills/maa-project-create/SKILL.md) |
| Add a feature or select a parameter channel | [Adding features](docs/knowledge/add-feature.md) |
| Change nodes, options or Python extensions | [Modifying features](docs/knowledge/modify-feature.md) |
| Look up nodes, `next`, `on_error` or `[JumpBack]` | [Pipeline reference](docs/knowledge/pipeline-reference.md) |
| Choose checks, debug or validate runtime behavior | [Testing and acceptance](docs/knowledge/test-feature.md) |
| Bump versions, sync dependencies, tag or publish | [Releases](docs/knowledge/release-version.md) |
| Maintain the environment, site or documentation | [Developer guide](docs/开发者文档/开发者文档入口.md) |

Use `pyproject.toml`, `uv.lock` and `package.json` for dependencies and commands. Editor/schema settings and launch profiles live in `.vscode/settings.json` and `.vscode/launch.json`. Site navigation is defined in `sidebars.js` and `docusaurus.config.js`.

### Everything Maa

The 13 upstream skill directories under `.agents/skills/` follow [Everything-Maa v0.2.1](https://github.com/KhazixW2/Everything-Maa/tree/ad590506eb9a21e78b709418bedafc4ac0068d38/skills) ([MIT license](.agents/skills/Everything-Maa.LICENSE)). `maa-feature-development` and `maa-crop-replay` are local and take precedence. Keep one entry per skill. Do not use the installer, change user or Codex settings, enable MCP servers or fetch moving tool versions. External runtimes are separate, optional, version-reviewed tools. Discovery only inspects an explicitly supplied local path; finding a Skill does not authorize executing it.

- Apply project rules to every example. Keep Chinese names, JSONC comments and the existing parameter channels. The offline generators print snippets. Use controller-space dimensions from the recognition frame or a verified explicit size, not the orientation of a preview. Never infer permission to explore a device, select the first ADB target or launch the Agent directly.
- For updates, compare the pinned commit above with the candidate tag in a read-only upstream checkout using `git -C <upstream> diff <pin> <candidate> -- skills/ LICENSE THIRD_PARTY_NOTICES.md packages/cli/`. Check added or removed files, dependency and installer changes, and affected callers before adopting any delta. Compare upstream `skills/<name>/` against `.agents/skills/<name>/` at the old pin first. Preserve local routing, bounded discovery, offline generation, and the graph, history and diagnosis adaptations. Never copy over the whole tree.
- Update the pin and license together with the reviewed changes. Check metadata, relative links, the offline index, explicit-root locators, and both generators on landscape, portrait, non-16:9 and missing-size inputs. Keep local frames, logs and generated inventories out of commits.

## Runtime & Tooling

- Use **uv** and `uv run` rather than system packages. Python minimum: 3.12; `.python-version` selects 3.13. Check `pyproject.toml`, `uv.lock` and the Android build configuration for MaaFW pins.
- The development PI uses `.venv/Scripts/python.exe`. A cross-platform build matrix does not make the entry point portable. CI packages Windows x64/ARM64 and Android arm64/x64. Desktop UI builds require .NET 10; see `android/build-config.json` and workflows for Android tooling.
- Use **Node.js >=20 and npm** for the site. Keep `package-lock.json`; do not add a second lockfile.
- Use Node.js 22.15+ for `maa-tools`. `maatools.config.mts` derives the native version from the shared pin in `android/build-config.json`. The first check or test fetches the platform binding into `node_modules/.cache/maa-tools/`.
- Never print or commit tokens from `scripts/config.toml`. Do not treat machine-specific paths in `assets/config/` as defaults. Start migrations with `--dry-run`. Changelog generation and packaging write files; do not use them as read-only probes.

## Testing & QA

- For desktop packaging, run the affected `tests/test_*` modules, then
  [check the extracted ZIPs](docs/knowledge/test-feature.md#桌面成品检查).
  Run `--runtime` only on a fresh, trusted, disposable copy on matching Windows hardware. A DLL probe cannot confirm
  which library the GUI actually selects at startup, nor can it verify IPC or device control.
- Under `.github/workflows/`, `check.yml` runs locked Python and resource checks on Ubuntu; `docs.yml` builds the site independently. Pushes and PRs use path filters. Dispatch `check.yml` to run both.
- `install.yml` builds Windows x64 for relevant PRs and adds Android arm64 on `main` pushes. For validation without publishing, use `gh workflow run install.yml --ref <branch> -f target=all`. Only a `v*` tag push publishes, after both Windows clients and Android build for both architectures and all checks succeed. See [build targets](docs/开发者文档/content/Android构建与发布.md#构建入口与发布边界).

- Match checks to the change. Report what was actually verified: static review, resource loading, plugin recognition, offline control flow or live execution. None implies the next. Verify Python registration separately from resource loading; see [testing and acceptance](docs/knowledge/test-feature.md) for runtime differences and side effects.
- For game image recognition bugs, obtain an original in-game frame showing the reported condition and reproduce the failure with the unchanged recognizer before editing production templates, masks, ROIs, thresholds or recognition logic. If the frame is missing or the failure cannot be reproduced, mark the fix as blocked and state what evidence is missing. Do not change or commit a speculative fix. Verify the correction on the same real frame and independent positive and negative frames before claiming success.
- Synthetic samples are only for supplementary edge-case tests. Label them explicitly, including real screenshots with drawn or transplanted UI elements. Never use them as a substitute for the failing frame, as the basis for a production fix or as evidence that the reported bug is resolved.
- Use the existing Maa Crop session for capture, interactive tuning and green masks. Run `npm run maa:test` for repeatable recognition checks. Keep independent positive and confusable negative samples, retain only necessary pixels at their original coordinates, and label synthetic inputs. Never commit full device screenshots. For shared changes, cover each caller. Still images cannot verify timing, cancellation, cooldowns or stop paths.
- Live acceptance requires authorization to operate the game. On MuMu, verify options, completion, stopping and failure paths with the affected entries. If authorization, device access or a scene is missing, state what remains unverified.
- Android packaging tests: `uv run --locked python -m unittest discover -s tests -p test_android_packaging.py -v`. There is no npm `test` script or coverage gate.
- For site content or navigation changes, run `npm run docs:check` and preview affected pages. For changes limited to `AGENTS.md` or `.agents/skills/`, check local links and skill metadata instead. These files are outside the site and the existing Markdown hook scope.
