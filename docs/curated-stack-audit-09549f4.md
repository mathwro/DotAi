# DotAi curated stack audit

**Historical assessment · [DotAi v0.9.0, baseline 09549f4](https://github.com/mathwro/DotAi/tree/09549f4)**

> The checklist, recommendations, commands and references to “current” behavior below describe the original review, before maintainer decisions. For outcomes and open investigations see the [implementation plan](curated-stack-implementation-plan.md). For an existing installation follow the [upgrade guide](configuration.md#upgrading-from-v090), not the proposals below.

Start with sections 1–2 for compatibility issues. Sections 3–9 explain what each component contributes and what could be lost. Read section 13 before approving removals: changing a recommendation and uninstalling a component are different operations.

**Original discussion checklist** (not a progress tracker):

- [ ] **Hide Secrets:** use the supported enum value. Confirm the effective setting on fresh and upgraded profiles, including older supported OMP versions.
- [ ] **Skills runtime:** check Node and npx independently of web skills. Cover missing npx, Node below 22.20, the exact floor and a newer compatible version without forcing dependency updates.
- [ ] **MCP discovery:** count only globally effective providers for global health. Check a foreign home-only entry, a project-only entry, a native alias and a disabled server without modifying unrelated files.
- [ ] **Git consent:** make branch automation optional, or revise it upstream to separate planning from permission to commit. A simple fix should not silently authorize a commit by a worker either.
- [ ] **Testing:** choose targeted OMP verification or a deliberately configured strict TDD workflow. Avoid promising both incompatible policies.
- [ ] **Review and authoring:** decide separately on manual-only Ponytail Review and specialist Superpowers skill authoring. Keep the TDD prerequisite available for the latter.
- [ ] **RTK:** compare native and RTK output before deciding. Treat the binary, configure step and extension as a unit.
- [ ] **Graphify:** decide whether to offer it with uv as an opt-in. Preserve uv for independent Python use and avoid retiring it underneath retained Graphify installations.
- [ ] **Web guidance:** choose global or frontend-only use. Preserve the telemetry opt-out in the environment that actually runs the helper.
- [ ] **Documentation servers:** decide separately on Microsoft Learn availability and Context7 instruction injection. Verify existing native entries as well as new ones.
- [ ] **Installer privacy:** weigh anonymous reporting against the loss of upstream security assessments when opting out. [See the correction on opt-out methods.](#skills-installation-itself-has-a-privacy-boundary)
- [ ] **Rollout:** review new installation, unchanged personal manifest, locally customized manifest, declined cleanup and restoration paths before publishing any change.

## Contents

1. [Decisions ranked by impact](#1-decisions-ranked-by-impact)
2. [Compatibility findings](#2-compatibility-findings)
3. [Complete package and integration inventory](#3-complete-package-and-integration-inventory)
4. [Complete skill inventory](#4-complete-skill-inventory)
5. [Actual workflow conflicts](#5-actual-workflow-conflicts)
6. [RTK deserves a fresh decision](#6-rtk-deserves-a-fresh-decision)
7. [Graphify: useful capability, wrong installation scope](#7-graphify-useful-capability-wrong-installation-scope)
8. [Modern Web Guidance: a valuable but unusually intrusive skill](#8-modern-web-guidance-a-valuable-but-unusually-intrusive-skill)
9. [MCP servers: retain capability without surrendering workflow policy](#9-mcp-servers-retain-capability-without-surrendering-workflow-policy)
10. [Context consumption and activation](#10-context-consumption-and-activation)
11. [Trust and automatic upkeep](#11-trust-and-automatic-upkeep)
12. [Gaps and possible additions](#12-gaps-and-possible-additions)
13. [Adoption, cleanup and restoration](#13-adoption-cleanup-and-restoration)
14. [Evidence and limits](#14-evidence-and-limits)
15. [Questions for discussion](#15-questions-for-discussion)

---

**Recommendation: keep the core stack, fix three compatibility issues, and move several opinionated workflows out of the global defaults.**

The most consequential findings aren't about context consumption. They're about whether the recommended setup works with current upstream releases, what actions skills authorize, and how much of the stack OMP now provides natively.

**Audit scope.** This was a read-only source audit. No installations, refreshes, upstream helpers, credential inspection or personal configuration operations were performed.

## 1. Decisions ranked by impact

| Priority | Recommendation | Impact | Confidence |
|---|---|---|---|
| 1 | Correct the OMP Hide Secrets configuration | Critical | High |
| 2 | Align Node.js requirements with the actual Skills CLI | High | High |
| 3 | Correct MCP discovery assumptions | High | High |
| 4 | Make `choosing-branch-structure` optional | High | High |
| 5 | Make strict Superpowers TDD optional | High | High |
| 6 | Reconsider RTK as an automatic integration now that OMP has native compression | High | Medium |
| 7 | Make Modern Web Guidance optional | Medium–high | High |
| 8 | Make Graphify and its dedicated dependency optional | Medium | High |
| 9 | Reduce overlapping review and skill-authoring workflows | Medium | Medium–high |
| 10 | Make Microsoft Learn optional and constrain Context7's automatic instructions | Medium | Medium |

My proposed end state:

| Component | Current global baseline | Proposed global baseline |
|---|---:|---:|
| Packages | 7 | 4 |
| Named skills | 13 | 8 |
| Skill repositories | 7 | 6 |
| MCP servers | 2 | 1 |
| Executable OMP extensions | 1 | 0 |
| Marketplaces | 0 | 0 |
| Plugins | 0 | 0 |

This assumes adopting the RTK recommendation after resolving the remaining performance question. Nothing needs to be permanently retired or replaced with another third-party product.

---

## 2. Compatibility findings

These deserve attention independently of the curation decisions.

### 2.1 Hide Secrets is configured using an obsolete CLI value

**Severity: Critical — high confidence**

DotAi currently declares:

```json
["omp", "config", "set", "secrets.enabled", "true"]
```

Current OMP **v19.8.4** defines this setting as an enumeration:

| Value | Behavior |
|---|---|
| `auto` | Default. Protects detected pasted secrets and explicitly saved secrets. |
| `on` | Also scans environment secrets, configured secret entries and built-in credential patterns. |
| `off` | Disables protection. |

The distinction is important: OMP migrates **existing boolean configuration values**, but its current CLI parses new values against the enum. The string `true` is not an allowed enum value.

I traced the released CLI's setting parser and error path. This is a source-confirmed incompatibility, not a runtime test.

Sources:

- `stack.example.json` — Oh My Pi configure recipe
- `dotai_app/packages.py:268` — configuration runs during reconciliation, including when a package is already installed
- [OMP secrets configuration](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/secrets/settings.ts)
- [OMP CLI setting handler](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/cli/config-cli.ts)
- [OMP enum parser](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/config/registry.ts)
- [Legacy boolean migration](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/config/settings.ts)

**Recommendation:** retain Hide Secrets globally, change its configured value to `on`.

- **Before:** reconciliation can fail while attempting to establish the promised privacy setting.
- **After:** reconciliation explicitly requests the stronger supported mode.
- **Regression risk:** older OMP installations that support only booleans. Establish the compatibility boundary before implementation.
- **Maintenance:** check setting compatibility when OMP changes its configuration contract, not on every release.

Hide Secrets also deserves more precise expectations. It is provider-facing redaction, not a sandbox. It does not prevent an executable, extension or MCP server from receiving information through its own operations.

### 2.2 The Skills CLI now requires Node.js 22.20+

**Severity: High — high confidence**

DotAi executes `npx --yes skills@latest` for skill installation and refresh.

The published Skills CLI **1.11.0** requires Node.js **22.20.0 or newer**. This affects the entire skill stack, not just frontend development.

| Check | Current requirement |
|---|---|
| DotAi Node.js package | Binary responds to `node --version` |
| DotAi Modern Web Guidance doctor diagnostic | Node ≥22.0 |
| Modern Web Guidance CLI | Node ≥22 |
| Current Skills CLI | Node ≥22.20.0 |

A machine with Node 22.10 can satisfy DotAi's existing checks while falling outside the installer's supported runtime. Ubuntu 24.04's standard Node package is older still.

The baseline also checks `node`, not whether a usable `npx` is available.

Sources: [published Skills CLI metadata](https://registry.npmjs.org/skills/latest), [Skills CLI documentation](https://github.com/vercel-labs/skills), [Ubuntu Noble package](https://packages.ubuntu.com/noble/nodejs), `dotai_app/skills.py:19`, `dotai_app/health.py:289`.

**Recommendation:** establish the runtime requirement at the skill-installer level, independently of Modern Web Guidance. Diagnose both the Node version and runner availability.

- **Before:** an apparently healthy Node installation can leave every skill installation unsupported.
- **After:** users receive an actionable prerequisite diagnosis before skill reconciliation.
- **Regression risk:** simply adding a minimum version to the existing distro recipe may cause repeated unsuccessful upgrades or interfere with project-managed Node installations.
- **Maintenance:** follow the installer's supported runtime floor. Preserve opt-in updates for existing dependencies.

I would not introduce another global Node version manager automatically.

### 2.3 DotAi can recognize MCP providers that current OMP won't use

**Severity: High — high confidence**

DotAi checks a broad set of provider files, including home-directory Cursor, VS Code, Claude and OpenCode configuration. It also examines project configuration relative to the DotAi checkout.

Current OMP explicitly documents that other tools' home-directory configurations are not imported. Its supported project-provider discovery is also narrower and relative to the active project.

Concrete failure case:

1. Context7 exists only in a user's home Cursor configuration.
2. DotAi finds the matching URL and treats the requirement as satisfied.
3. Reconciliation skips writing the native OMP entry.
4. An OMP session in an unrelated repository does not receive Context7.

A project-local server found in the DotAi checkout poses a similar scope problem for a supposedly global requirement.

Sources: `dotai_app/mcp.py:22-44`, `dotai_app/mcp.py:136`, [OMP MCP configuration](https://github.com/can1357/oh-my-pi/blob/v19.8.4/docs/mcp-config.md), [native discovery](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/discovery/builtin.ts), [Claude discovery](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/discovery/claude.ts).

**Recommendation:** distinguish globally effective OMP providers from project-specific or foreign configuration. Preserve unrelated provider files, but don't let an inaccessible provider satisfy global health.

- **Before:** configuration can be reported healthy without the desired capability being available.
- **After:** the default OMP profile receives the integration wherever intended.
- **Regression risk:** users relying on cross-provider deduplication may see a proposal to create a native entry. Preserve aliases, explicit disables and authentication fields.
- **Maintenance:** track OMP's provider contract rather than independently expanding the discovery list.

---

## 3. Complete package and integration inventory

### Packages

| Component | Disposition | Distinct value and cost |
|---|---|---|
| [curl](https://curl.se/) | **Keep global** | Required by managed Linux download recipes; generally useful for HTTP inspection. Already has no managed routine update. |
| [GitHub CLI](https://cli.github.com/) | **Keep global** | PRs, issues, workflows, API operations and review replies. OMP's own GitHub integration uses `gh`. Requires separate authentication for protected operations. |
| [Node.js](https://nodejs.org/en/download) | **Keep global** | Required for the Skills CLI. Retain dependency update policy, but address the runtime mismatch above. |
| [Oh My Pi](https://github.com/can1357/oh-my-pi/releases/tag/v19.8.4) | **Keep global** | The harness itself: agent execution, editing, search, LSP, browser, review, commands, MCP and extensions. Requires provider access for normal AI use. |
| [RTK](https://github.com/rtk-ai/rtk/releases/tag/v1.4.0) | **Make optional** | Specialized output compression, tracking, recall and cross-harness use. Strong overlap with current OMP. Adds executable behavior and local retention. |
| [uv](https://docs.astral.sh/uv/concepts/tools/) | **Make optional** | Excellent isolated Python tool management. Graphify is its only direct baseline consumer. Useful independently for Python developers. |
| [Graphify](https://github.com/Graphify-Labs/graphify) | **Make optional** | Persistent architecture and dependency graphs. Substantial installation footprint for a capability that requires explicit project indexing. |

`uv` should remain in the dependency update group whenever selected. Its optionalization should be coupled to Graphify's, not implemented as an independent removal that leaves Graphify's installation recipe broken.

### Extensions, servers and settings

| Component | Disposition | Distinct value and cost |
|---|---|---|
| [RTK Pi extension](https://github.com/rtk-ai/rtk/blob/v1.4.0/hooks/pi/rtk.ts) | **Make optional** | Automatic Bash rewriting. Requires RTK, registration, compatible event handling and restart. Duplicates part of OMP's native shell minimization. |
| [Context7 MCP](https://github.com/upstash/context7) | **Keep global** | Broad, version-aware library documentation retrieval. Remote queries and externally supplied instructions warrant tighter activation policy. |
| [Microsoft Learn MCP](https://learn.microsoft.com/en-us/training/support/mcp) | **Make optional** | Excellent official Microsoft documentation and sample search. Specialist benefit outside Microsoft-centric projects is limited. |
| OMP `secrets.enabled` | **Replace** | Replace the obsolete value with `on`; retain the privacy capability globally. |
| Modern Web Guidance `DISABLE_TELEMETRY=1` | **Keep with optional skill** | Important privacy default. Must travel with any recommended installation of that skill. |
| Marketplaces and plugins | **Keep empty** | No demonstrated need for an additional global plugin ecosystem. |
| `ompRouting: null` | **Keep optional** | Provider selection, fallback and usage policies are account-specific and require explicit authentication. |

The managed configuration is declared in `stack.example.json:163-180`. DotAi does not globally install additional specialist agents, Markdown commands or the full Superpowers plugin.

---

## 4. Complete skill inventory

I inspected all 13 selected upstream `SKILL.md` files, their trigger descriptions and relevant supporting material.

The sizes below are rounded upstream file sizes, including frontmatter. **They are not measured token consumption.** Supporting references are additional and generally loaded on demand.

| Skill | Disposition | Approx. size | Distinct value and cost |
|---|---|---:|---|
| [ponytail](https://github.com/DietrichGebert/ponytail/blob/c01848810e995f356b91dfcf5d1d24fa8c5dda67/skills/ponytail/SKILL.md) | **Keep global** | 3.5 KB | Practical simplification ladder, scope completeness and dependency restraint. Broad trigger and session-long behavior. |
| [ponytail-review](https://github.com/DietrichGebert/ponytail/blob/c01848810e995f356b91dfcf5d1d24fa8c5dda67/skills/ponytail-review/SKILL.md) | **Make optional** | 5.3 KB | Useful connected-code and overengineering review. Substantial overlap with native OMP review and rigid reporting requirements. |
| [test-driven-development](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/test-driven-development/SKILL.md) | **Make optional** | 9.6 KB | Strong regression-first discipline. Directly conflicts with OMP's current verification workflow. |
| [verification-before-completion](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/verification-before-completion/SKILL.md) | **Keep global** | 3.6 KB | Maps success claims to fresh evidence, including delegated work and requirements. Some duplication but useful discipline across workflows. |
| [receiving-code-review](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/receiving-code-review/SKILL.md) | **Keep global** | 6.2 KB | Verifies feedback rather than accepting it blindly. Distinct from performing a review. Can block independent fixes over one unclear comment. |
| [writing-skills](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/writing-skills/SKILL.md) | **Make optional** | 16.8 KB | Serious skill validation and pressure testing. Specialist workflow, multiple model calls, executable helper and publication instructions. |
| [grilling](https://github.com/mattpocock/skills/blob/6634aff3416b6cd9cc6ac825ab68349096ff35eb/skills/productivity/grilling/SKILL.md) | **Keep global** | 1.9 KB | Structured clarification and stress-testing decisions. Narrow intentional trigger. Multiple question rounds and delegation cost only when used. |
| [writing-for-agents](https://github.com/mattpocock/skills/blob/6634aff3416b6cd9cc6ac825ab68349096ff35eb/skills/productivity/writing-for-agents/SKILL.md) | **Keep global** | 10.9 KB | Improves durable agent instructions, progressive disclosure and discovery. Broader utility than skill authoring alone. |
| [choosing-branch-structure](https://github.com/mathwro/Skills/blob/113ce41c5b60967fb4450f84c2daa59e5f3b6d86/skills/choosing-branch-structure/SKILL.md) | **Make optional** | 5.3 KB | Useful delivery planning and isolation, but now directs automatic commits, worktrees and delegation. |
| [commit-and-document](https://github.com/mathwro/Skills/blob/113ce41c5b60967fb4450f84c2daa59e5f3b6d86/skills/commit-and-document/SKILL.md) | **Keep global** | 4.6 KB | Explicit finalization, documentation audit, scoped staging and commit safety. More comprehensive than commit-message generation. |
| [emil-design-eng](https://github.com/emilkowalski/skills/blob/HEAD/skills/emil-design-eng/SKILL.md) | **Keep global** | 27.9 KB | Detailed component interaction craft, motion judgment and accessible behavior. Large activation cost, but unusually targeted and text-only. |
| [web-design-guidelines](https://github.com/vercel-labs/agent-skills/blob/HEAD/skills/web-design-guidelines/SKILL.md) | **Keep global** | 2.1 KB | Explicit UI and accessibility review across many recurring concerns. Bundled offline rules, no runtime dependency. |
| [modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance/blob/HEAD/skills/modern-web-guidance/SKILL.md) | **Make optional** | 9.0 KB | Valuable current web-platform guidance. Broad mandatory trigger, separately updated executable and default-on upstream telemetry. |

### Why I would retain Ponytail

Current OMP itself provides meaningful engineering guidance: prefer boring solutions, delete deadweight, reuse existing patterns, fix the root cause and complete every requested behavior.

That is genuine overlap, established from the [upstream OMP system prompt](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/prompts/system/system-prompt.md), not from DotAi's repository instructions.

Ponytail still contributes a distinct, concrete decision procedure:

1. Does the proposed code need to exist?
2. Can the existing codebase solve it?
3. Can the standard library or platform solve it?
4. Is a suitable dependency already installed?
5. What is the smallest readable implementation?

That procedure is more specific than OMP's general guidance. The skill is small, and its behavior transfers to other compatible agents discovering universal skills.

Its broad trigger, prescribed closing remarks and shortcut comments are costs, but I don't see enough evidence to remove it.

### Why retain both frontend text skills?

They serve different purposes:

- **Emil:** how an interaction should feel.
- **Web Design Guidelines:** whether the implementation meets a broad set of interface-quality rules.

Emil is expensive when activated, but its trigger now includes **“and no narrower skill fits.”** It does not introduce executable helpers, permissions or network calls.

One limitation: Emil references a sibling `choreograph` skill that DotAi does not install. I would not automatically add that sibling merely to satisfy two references.

Vercel's current skill has improved its trust profile. It now explicitly says:

> Do not fetch rules from the network.

It ships an approximately 8 KB [bundled rules snapshot](https://github.com/vercel-labs/agent-skills/blob/HEAD/skills/web-design-guidelines/references/command.md). Earlier assumptions about fetching live instructions on every review no longer apply.

---

## 5. Actual workflow conflicts

These are source-based workflow traces, not simulated quality benchmarks. Trigger matching is model-mediated; the following combinations are plausible under OMP's default prompt, not guaranteed execution sequences.

### A. “Fix this bug”

Current likely matches:

- `ponytail`
- `choosing-branch-structure`
- `test-driven-development`
- `verification-before-completion`
- Additional web guidance if applicable

#### Conflict 1: strict TDD versus OMP

Current Superpowers TDD requires writing and running a failing test before implementing the fix. It also says:

> “Other tests” means the project's suite, not just your file.

It explicitly requires the project-wide test command even when the assignment names one test file.

Current OMP's [released system prompt](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/prompts/system/system-prompt.md) says:

> Run nothing while edits are still coming.

And:

> A whole suite ONLY when nothing narrower covers the change.

It also restricts new tests to requested cases or edge cases.

These are contradictory requirements, not complementary testing advice. The assistant cannot consistently satisfy both.

**Proposed workflow:** use OMP's native targeted verification, Ponytail's scope discipline and evidence-before-completion. Enable strict TDD deliberately where the project and harness policies support it.

**Regression:** losing automatic failing-first verification. This is a real loss, particularly for subtle regressions. Merely moving TDD to project scope doesn't resolve the harness conflict; strict adoption requires compatible OMP instructions or an explicit testing workflow.

#### Conflict 2: unrequested commits

The current branch skill says:

> Commit completed, verified work before finishing or handing it back, unless the user explicitly requests uncommitted changes.

It also mandates incremental milestone commits and directs delegated agents to provide committed handoffs.

Meanwhile, `commit-and-document` says:

> Do not commit without the user's explicit invocation of this skill.

The second skill does not normally activate for “fix this bug.” Its safeguard therefore cannot be assumed to override the first.

This is especially consequential because [OMP's documented default approval mode](https://github.com/can1357/oh-my-pi/blob/v19.8.4/docs/approval-mode.md) is `yolo`, subject to applicable tool and policy restrictions.

**Proposed workflow:** an ordinary fix no longer carries an implicit requirement to change branches or commit. Explicit finalization remains available.

**Regression:** no automatic branch isolation, checkpointing or stacked-work planning. Teams that want these policies should opt in, ideally through repository-specific guidance.

### B. “Review my PR”

Current matches include Ponytail and Ponytail Review. OMP also supplies a native `/review` workflow.

| Capability | Ponytail Review | Native OMP `/review` |
|---|---|---|
| Connected-code inspection | Explicitly required | Reviewer investigation |
| Overengineering emphasis | Strong | General review |
| Independent reviewer agents | Not required | Built in |
| Large-diff parallelization | Not prescribed | Built in |
| Output | Must/should/nice-to-have, ship verdict | Priorities, correctness and confidence |
| Automatic edits | No | Review-oriented |

[OMP's native review](https://github.com/can1357/oh-my-pi/blob/v19.8.4/docs/slash-command-internals.md#15-bundled-command-note-review) supports local changes, commits and remote PRs. It dispatches reviewer agents and scales the review according to diff size.

Ponytail Review remains useful for a plain-English, simplification-focused second opinion. Its reporting format competes with the native review format, however, and repeating both full workflows is potentially expensive.

**Proposed workflow:** native `/review` for ordinary reviews; optional Ponytail Review for a deliberate maintainability or overengineering pass.

**Regression:** natural-language reviews may receive less explicit load analysis and simplification guidance. Native specialist review also depends on the task tool and available model access.

**Keep `receiving-code-review`.** Handling feedback is a different workflow: determine whether a requested change is technically correct before implementing it.

### C. “Polish this drawer interaction”

Modern Web Guidance demands execution first for client-side web work. Emil addresses interaction feel. Vercel's skill becomes relevant if the user also requests an audit.

There is genuine complementary value:

- Google can identify native browser capabilities and compatibility fallbacks.
- Emil explains momentum, interruption, drag thresholds and motion.
- Vercel checks keyboard access, focus and reduced motion.

There are also competing directives:

- Google's [drawer guidance](https://github.com/GoogleChrome/modern-web-guidance/blob/HEAD/skills/modern-web-guidance/guides/ui-components/navigation-drawer.md) favors a native scroll-snap solution without custom pointer-event code.
- Emil provides detailed custom-drag techniques.
- Emil requests a single Before/After/Why review table.
- Vercel requires terse, grouped `file:line` findings without a preamble.

**Proposed workflow:** Emil for interaction work, Vercel for an explicit compliance audit, Google when modern web-platform discovery is materially useful.

**Regression:** without Google's automatic search, the agent may overlook newer native alternatives. That is the strongest argument for retaining it in frontend-heavy projects.

OMP's [native browser capability](https://github.com/can1357/oh-my-pi/blob/v19.8.4/docs/tools/browser.md) is the appropriate first choice for actual visual verification, provided Eval and browser support are enabled and a usable browser runtime is available. The skills themselves do not provide browser execution.

### D. “Prepare and commit these changes”

`commit-and-document` and `verification-before-completion` are complementary here.

OMP already has an [`omp commit` command](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/commands/commit.ts), with commit-message generation and changelog support. Its native workflow also offers atomic change splitting.

What `commit-and-document` adds is the explicit repository-specific audit:

- Check applicable agent instructions and durable conventions.
- Update user-facing documentation only where necessary.
- Protect unrelated changes.
- Validate and inspect the intended staged content.
- Commit only on an explicit finalization request.

There are still minor conflicts with OMP's restrictions on Git-based post-edit verification, and the skill assumes an existing Git HEAD for parts of its inspection. Neither warrants removing the broader workflow.

**Recommendation:** retain it and reconsider the separate branch skill, rather than installing another commit utility.

### E. “Improve this skill”

Both `writing-for-agents` and `writing-skills` activate.

The former provides information architecture and concise instruction design. The latter is a specialized validation methodology requiring:

- Baseline agent-failure experiments.
- Fresh-context pressure scenarios.
- Five or more repetitions per wording variant for behavior-shaping guidance.
- Individual checklist tracking.
- TDD background knowledge.
- A deployment checklist that includes committing and potentially pushing to a fork.

Its supporting directory contains approximately 89 KB of references and an executable [Graphviz renderer](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/writing-skills/render-graphs.js). The renderer requires separately installed Graphviz and writes diagram files.

**Proposed workflow:** ordinary agent-facing documentation uses `writing-for-agents`. Dedicated skill development can opt into both Superpowers authoring and TDD, with appropriate execution permissions.

**Regression:** casual skill authors lose systematic trigger and pressure testing. Serious skill authors retain access without imposing the entire methodology on unrelated work.

---

## 6. RTK deserves a fresh decision

This is the most significant change in my assessment of the executable stack.

**Current OMP has its own output minimizer, enabled by default.**

That is materially different from relying solely on ordinary output truncation.

The released OMP source includes:

- Native filters for Git, GitHub CLI, Cargo, Python, JavaScript tests, Docker, Go, Ruby, .NET and other development tools.
- Additional declarative filters.
- Original-output artifact retention when minimized output replaces the raw stream.
- Configuration for enabling, excluding or limiting filters.

Sources: [default shell settings](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/exec/settings.ts), [native filters](https://github.com/can1357/oh-my-pi/tree/v19.8.4/crates/shell/src/minimizer/filters), [Bash executor](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/exec/bash-executor.ts).

### What RTK still adds

| Capability | Native OMP | RTK |
|---|---|---|
| Development-command output minimization | Yes | Yes |
| Recovery of original output | Artifact-based | Recall database |
| Usage and savings history | Not equivalent to RTK tracking | Yes |
| Works independently of OMP | No | Yes |
| Additional command-rewrite process | No external RTK process | Yes |
| Separate tracking and recall storage | No RTK database | Yes |

RTK is not obsolete. Its incremental benefit for a person using only OMP is simply less obvious now.

### What the current integration actually does

DotAi runs `rtk init -g --agent pi`, creates the embedded TypeScript extension and registers its path with OMP.

The current [RTK extension](https://github.com/rtk-ai/rtk/blob/v1.4.0/hooks/pi/rtk.ts):

- Intercepts eligible Bash tool calls.
- Runs `rtk rewrite` with a two-second timeout.
- Mutates the command when a rewrite is available.
- Leaves commands alone on errors or unsupported inputs.
- Does not provide a permission boundary.

I checked [OMP's corresponding agent-loop contract](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/agent/src/types.ts). In-place argument mutation is supported for model-issued tool calls. There is no source-based reason to declare the integration broken.

However, DotAi's extension status verifies registration and source availability, not whether rewriting actually occurred.

### Additional trust considerations

Current RTK has separate local tracking and recall facilities:

- Tracking history defaults to 90 days and can include command labels and working directories.
- Recall can retain failed or elided output, with documented size and retention limits.
- Network telemetry requires consent. The interactive first-consent prompt defaults to Yes, but DotAi runs the configuration command with noninteractive stdin, so that prompt is normally skipped.

Sources: [tracking implementation](https://github.com/rtk-ai/rtk/blob/v1.4.0/src/core/tracking.rs), [configuration and recall](https://www.rtk-ai.app/docs/getting-started/configuration/#recall-system), [telemetry implementation](https://github.com/rtk-ai/rtk/blob/v1.4.0/src/core/telemetry.rs), `dotai_app/runtime.py:186`.

**Recommendation: make RTK and its Pi extension a paired opt-in.**

- **Before:** OMP uses its native output handling plus a separate command rewriter.
- **After:** ordinary users rely on native minimization. Users wanting explicit RTK commands, savings reporting, recall or cross-harness support retain the existing integration.
- **Regression:** potentially worse compression or failure presentation for particular commands. This has not been measured.
- **Maintenance:** retain the current verified installation recipe for opt-in users. No second extension or alternate Codex integration is necessary.

> **Decision requiring evidence**
>
> I would compare representative Git diffs, failing test output, package operations and build diagnostics before actually retiring RTK from the default.
>
> Measure useful information retained, recovery of omitted failures, latency and resulting model-visible output — not just reported compression percentages. Native feature overlap alone does not establish performance parity.

---

## 7. Graphify: useful capability, wrong installation scope

The repository has already made the important decision to stop installing the broad Graphify Pi skill automatically.

The remaining question is whether every user needs the CLI.

Current Graphify installation:

- Uses the `graphifyy` distribution.
- Requests Python 3.13 through uv.
- Can trigger a Python runtime download.
- Installs a substantial dependency set, including NumPy, NetworkX, tree-sitter and numerous grammar packages.
- Does not generate a graph automatically.
- Does not register a working MCP service or Pi guard automatically.

Sources: [Graphify package metadata](https://github.com/Graphify-Labs/graphify/blob/05849b4d4fca94a4cba8b70501346720246106ed/pyproject.toml), [uv Python downloads](https://docs.astral.sh/uv/concepts/python-versions/).

OMP already supplies source search, symbol navigation, LSP operations and specialist investigation. These address most everyday repository navigation without prior indexing.

Graphify still adds a distinct capability for repeated, persistent, cross-module architecture analysis.

### Important invocation effects

- Explicit code-only extraction can operate locally without provider credentials and writes `graphify-out/`.
- Mixed semantic extraction can select cloud providers using existing credentials.
- Ordinary invocations after upgrades can refresh previously installed Graphify skills and migrate recognized older integrations. The baseline's version probe is exempt from that refresh.
- Explicit Git hook installation can introduce multiple hooks, a merge driver and `.gitattributes` changes.

Sources: [CLI startup and refresh](https://github.com/Graphify-Labs/graphify/blob/05849b4d4fca94a4cba8b70501346720246106ed/graphify/__main__.py), [provider selection](https://github.com/Graphify-Labs/graphify/blob/05849b4d4fca94a4cba8b70501346720246106ed/graphify/llm.py), [hook implementation](https://github.com/Graphify-Labs/graphify/blob/05849b4d4fca94a4cba8b70501346720246106ed/graphify/hooks.py).

**Recommendation:** offer Graphify together with uv as an optional architecture-analysis setup.

- **Before:** everyone installs the runtime and graph tooling, even if they never index a project.
- **After:** users needing repeated architecture analysis retain the existing package recipes and explicitly generate graphs in selected projects.
- **Regression:** no immediate Graphify availability on a fresh machine; Python developers may still independently want uv.
- **Maintenance:** retain the working recipe and explicit extraction guidance. Don't introduce automatic indexing, hooks or a global Graphify skill.

---

## 8. Modern Web Guidance: a valuable but unusually intrusive skill

This is the only selected skill whose standard workflow requires executing a separately distributed, automatically updated search application.

### Installation versus invocation

| Stage | Actual behavior |
|---|---|
| DotAi skill reconciliation | Installs instructions and supporting guides into the universal skills directory. |
| First matching web task | Requests npm/pnpm execution of `modern-web-guidance@latest`. |
| Search and retrieval | Uses locally packaged search data and models; may retrieve multiple guides. |
| Large results | Can write temporary Markdown for subsequent reading. |
| Telemetry | Upstream enables usage and generated-query telemetry unless opted out. |

The current npm package is approximately **17 MB unpacked**. That is an installation footprint, not model context consumption.

The upstream skill's trigger is particularly broad:

> MANDATORY: Execute FIRST for all HTML/CSS and clientside JS tasks. Do NOT skip.

Its workflow can therefore add executable discovery, network/cache permissions, search, retrieval and cross-checking before routine frontend edits.

Sources: [skill](https://github.com/GoogleChrome/modern-web-guidance/blob/HEAD/skills/modern-web-guidance/SKILL.md), [published npm metadata](https://registry.npmjs.org/modern-web-guidance/latest), [distribution filter](https://github.com/GoogleChrome/modern-web-guidance-src/blob/2dec81681c6730166f45a76ed27c0b202c148cf1/src/build/publish-skills.ts), [telemetry implementation](https://github.com/GoogleChrome/modern-web-guidance-src/blob/2dec81681c6730166f45a76ed27c0b202c148cf1/src/cli/telemetry/clearcut-logger.ts).

### Privacy

DotAi's existing `DISABLE_TELEMETRY=1` declaration is a good mitigation.

Two limitations matter:

1. OMP's inherited process environment and project `.env` take precedence over its managed agent `.env`.
2. Direct CLI execution outside OMP does not inherit DotAi's managed OMP defaults automatically.

Current upstream telemetry can include the generated search query verbatim, retrieved guide identifiers and usage information. It is not equivalent to uploading an entire source repository, but queries can still contain sensitive information.

[OMP environment precedence](https://github.com/can1357/oh-my-pi/blob/v19.8.4/docs/environment-variables.md) · `dotai_app/omp.py:233`

**Recommendation:** make it optional for frontend-focused development, preserving the privacy setting.

Do not simply move it into the project-skills guide without also documenting how to disable telemetry in the actual execution environment. A project-scoped skill installation alone would lose DotAi's current managed privacy mitigation.

---

## 9. MCP servers: retain capability without surrendering workflow policy

### Context7 — keep globally

Context7 provides meaningful value over generic web search:

- Resolving library identities.
- Retrieving focused documentation and examples.
- Targeting versions.
- Reducing reliance on stale model knowledge.

OMP's native web search and URL reader are useful alternatives, but not identical capabilities.

The baseline configures the hosted HTTP endpoint without credentials. [Context7's first-party documentation](https://context7.com/llms.txt) supports anonymous access with lower rate limits; personal authentication can raise them.

The concern is its server-provided instructions. Current [Context7 source](https://github.com/upstash/context7/blob/master/packages/mcp/src/lib/server-instructions.ts) contains strongly worded requirements to call it before library-related work. The upstream implementation also supports instruction experiments.

OMP includes server instructions by default, independently of whether every tool schema is exposed in full.

**Recommendation:** retain the server but make automatic instruction injection optional, using OMP's supported `instructions: false` capability.

- **Before:** a remote server can impose additional workflow requirements on many unrelated turns.
- **After:** documentation tools remain available for intentional selection without the server's blanket policy.
- **Regression:** potentially fewer timely documentation lookups.
- **Prerequisite:** OMP-native MCP configuration and correct handling of this field by DotAi.
- **Maintenance:** review the integration contract only when its capabilities or data-handling behavior changes.

This is not currently a reliable manifest-only migration. `dotai_app/mcp.py` does not include `instructions` in its semantic satisfaction comparison, so an already matching provider could retain its existing behavior.

### Microsoft Learn — make optional

[Microsoft Learn MCP](https://learn.microsoft.com/en-us/training/support/mcp) provides three distinct official capabilities:

- Documentation search.
- Complete documentation retrieval.
- Code sample search.

It is publicly available without authentication or fees.

For Azure, Microsoft 365, Windows, .NET and Power Platform work, it can be preferable to generic documentation retrieval. For unrelated projects, it primarily adds another connection, catalog entries and remote instructions.

**Proposed workflow:** keep it in personal manifests for frequent Microsoft work, or configure it at project scope in `.omp/mcp.json`. Use ordinary web search and direct official documentation otherwise.

**Regression:** less convenient authoritative Microsoft sample discovery. Restoration is straightforward through the existing MCP integration mechanism.

Neither MCP server should receive credentials, proprietary implementation details or unnecessarily specific internal identifiers in search queries.

---

## 10. Context consumption and activation

The common assumption that every installed skill contributes its entire instruction body to every conversation is incorrect.

I checked [OMP's current discovery documentation](https://github.com/can1357/oh-my-pi/blob/v19.8.4/docs/skills.md), [system-prompt construction](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/system-prompt.ts) and [description rendering](https://github.com/can1357/oh-my-pi/blob/v19.8.4/packages/coding-agent/src/extensibility/skill-descriptions.ts).

### What is normally visible

| Material | When it enters context |
|---|---|
| Skill name and description | System prompt when a skill-capable reader is available and the skill isn't hidden |
| Skill body | When read or explicitly invoked |
| Supporting references | When subsequently read |
| Executable helper output | When invoked and returned |
| MCP server instructions | When supplied by connected servers, unless disabled |
| MCP tool definitions | Depends on OMP's mounted-command and tool exposure settings |
| RTK extension | Executes as a hook; does not add a separate skill description |

Current OMP preserves authored skill descriptions, collapsing whitespace rather than automatically shortening their trigger vocabulary.

The default tool-command configuration also allows discoverable MCP tools to be presented as a catalog with help retrieved on demand, rather than sending every full schema on every request.

### Estimated skill catalog reduction

I extracted the 13 upstream descriptions, collapsed whitespace and rendered entries using the default `- name: description` shape.

| Measure | Current | Proposed |
|---|---:|---:|
| Advertised skills | 13 | 8 |
| Description catalog characters | 3,879 | 2,202 |
| Reduction | — | 43% |

These are text-length estimates, not measured provider token counts. They exclude surrounding prompt structure, MCP instructions, activated bodies and project-specific skills.

Modern Web Guidance alone contributes approximately 855 description characters.

The larger benefit of the proposal is avoiding unnecessary activation and contradictory instructions, rather than saving a few hundred tokens on an otherwise idle turn.

### OMP already supports an excellent middle ground

Current OMP supports **`skills.manualSkills`**.

Matching skills remain installed and accessible through `/skill:<name>` or `skill://<name>`, but disappear from the automatically advertised skill catalog.

This means an existing user can retain specialized capabilities and automatic refresh without advertising them for every task.

Good candidates:

- `ponytail-review`
- `choosing-branch-structure`
- `writing-skills`
- `test-driven-development`
- `modern-web-guidance`

This setting does not resolve incompatible instructions once a skill is explicitly invoked, but it does prevent ordinary automatic matching.

DotAi does not currently manage this setting. Adding such management would require preserving user lists and respecting project overrides. I would initially document it as an option rather than introduce another reconciliation mechanism.

---

## 11. Trust and automatic upkeep

### Skills installation itself has a privacy boundary

DotAi invokes the published Skills CLI with automatic approval:

`npx --yes skills@latest add … --global --agent universal … --copy --yes`

The current upstream CLI:

- Runs automatically updated npm code.
- Supports anonymous installation telemetry.
- Can submit public GitHub repository and skill identifiers for security assessments.
- Does not require interactive confirmation when `--yes` is supplied.
- Allows telemetry and security-audit requests to be disabled together.

Sources: [Skills CLI telemetry documentation](https://github.com/vercel-labs/skills/blob/main/docs/troubleshooting.md#telemetry), [published installation implementation](https://cdn.jsdelivr.net/npm/skills@1.11.0/dist/_chunks/add.mjs), [confirmation logic](https://cdn.jsdelivr.net/npm/skills@1.11.0/dist/_chunks/pipeline.mjs).

DotAi currently passes Modern Web Guidance's environment declaration to that source's installer process. The other six sources do not receive that declaration automatically from DotAi.

This is a distinct policy question from Google's search-query telemetry. Disabling Skills CLI telemetry also disables its ordinary security-assessment requests.

> **Correction to the original audit:** In the same Skills CLI 1.11.0 revision, [`--no-telemetry`](https://github.com/vercel-labs/skills/blob/5a6667828c196eb777dd1dc55189464b6f08a333/src/config/cli.ts#L35-L59) disables usage reporting without disabling ordinary assessments. The [environment opt-outs](https://github.com/vercel-labs/skills/blob/5a6667828c196eb777dd1dc55189464b6f08a333/src/security/audit.ts#L116-L130) `DISABLE_TELEMETRY=1` and `DO_NOT_TRACK=1` suppress both. See the [adopted installer policy](configuration.md#installer-privacy-and-security-assessments).

**Recommendation:** make the tradeoff explicit to the maintainer. I would not silently disable the assessment functionality or claim the existing setup is telemetry-free.

### Source integrity and refresh

The current design of verifying local installation ownership rather than pinning every upstream revision remains appropriate.

I checked the published Skills CLI implementation because its generated agent table lists a potentially confusing alternative universal path. The current installer actually resolves the universal global copy to `~/.agents/skills/`, matching DotAi and OMP. Its global lock remains version 3.

Sources: [installer path resolution](https://cdn.jsdelivr.net/npm/skills@1.11.0/dist/_chunks/installer.mjs), [agent resolution](https://cdn.jsdelivr.net/npm/skills@1.11.0/dist/_chunks/discovery.mjs), [global lock](https://cdn.jsdelivr.net/npm/skills@1.11.0/dist/_chunks/global.mjs).

The local ownership check establishes correspondence with recorded installed content. It does **not** make a future upstream change trustworthy.

### What deserves maintainer attention

| Change | Recommended response |
|---|---|
| Ordinary wording, examples or guide refresh | Continue automatic updates |
| New executable helper, download or background process | Review behavior and ownership |
| New network destination or telemetry field | Review privacy implications |
| Newly mandatory authentication or permissions | Reassess global eligibility |
| New automatic Git mutations, publication or hooks | Require explicit curation decision |
| Runtime or discovery contract changes | Update compatibility assumptions |
| Renamed, archived or transferred repository | Re-establish source trust |

I found no clear evidence that any of the seven selected skill repositories is abandoned. The larger risk is active upstream development changing the scope of what a previously useful skill does.

---

## 12. Gaps and possible additions

**I would add no new global package, skill, plugin or MCP server in this round.**

There are genuine gaps, but existing capabilities cover them more economically.

| Workflow gap | Doing nothing | Better use of existing stack | Lightest alternative |
|---|---|---|---|
| Systematic debugging of difficult failures | Rely on model judgment | Focused reproduction, OMP LSP and debugger, targeted verification | Project-specific debugging procedure where repeated failures justify it |
| Preventing unrequested commits | Depend on assistant judgment | Remove automatic branch-policy trigger; use explicit finalization | Repository-specific Git consent guidance |
| Holistic product design | Component-level guidance only | Emil plus browser verification | Existing project-scoped Impeccable recommendation |
| Persistent architecture mapping | Repeated source exploration | OMP navigation and specialist investigation | Optional Graphify |
| Specialist documentation | Generic search for everything | Context7 and official URL reads | Optional Microsoft Learn |
| Advanced skill quality assurance | Ordinary instruction review | `writing-for-agents` | Optional Superpowers authoring workflow |

### Existing project-specific recommendations

I would keep `docs/project-skills.md` separate from the global baseline.

| Project capability | Assessment |
|---|---|
| Taste | Appropriate for selected marketing and art-direction work |
| Impeccable | Appropriate for deeper product-design work with separate executable review |
| Brandkit | Appropriate only with an available image-generation capability |
| Playwright CLI | Appropriate where native OMP browser access is inadequate or portability matters |

None is an obvious global addition. I would also retain the existing distinction between specialist agents, reusable skills and deliberate commands in `docs/agents-skills-commands.md`.

In particular, introducing another command solely to invoke an existing skill would duplicate OMP's native `/skill:<name>` support.

---

## 13. Adoption, cleanup and restoration

Changing the baseline is only half of the design. Existing installations must have predictable lifecycle behavior.

### New installations

A revised `stack.example.json` would be copied on first initialization. New users would receive the revised subset automatically.

Users would still authenticate OMP and GitHub separately. Optional routing would continue to require explicit post-authentication configuration.

### Existing installations

Pulling a release does **not** replace `stack.json`.

Existing users can:

1. Review `recommendations`.
2. Accept all, selected or no changes through `recommendations apply`, or through the eligible interactive update workflow.
3. Preview the resulting reconciliation with `plan`.
4. Apply the selected configuration and restart OMP where necessary.

Scoped, noninteractive and stack-only updates skip guided recommendation adoption.

Sources: `dotai_app/cli.py:284`, `dotai_app/recommendations.py:246`, `docs/extending.md:42`.

### Removal behavior differs by component

| Component | Effect of accepting its retirement | Restoration |
|---|---|---|
| Named skill | Verified, source-owned copies are retired immediately. | Restore the source selection and apply again. |
| Skill environment default | Removed from the managed block during subsequent full reconciliation. | Restore the declaration alongside the skill. |
| Package | Removed from manifest management; binary remains installed. | Restore recipe and apply. |
| MCP server | Recommendation removal alone does not uninstall the existing provider entry. | Restore the manifest declaration and reconcile. |
| OMP extension | Removing the recommendation does not remove existing registration. | Restore configuration recipe and extension declaration. |
| Graphify project data and hooks | Remain independently installed or generated. | Manage explicitly within affected projects. |

This has important implications:

- Removing RTK from the baseline will not stop an existing active extension. Explicitly unregister it before retiring its source file, and preserve independent Pi use.
- Removing Microsoft Learn from the baseline will not automatically stop existing OMP connections. Use explicit MCP cleanup while the declaration is still available, or deliberately manage the existing native entry.
- Graphify hooks, legacy skills and generated graphs need independent cleanup decisions.
- Removing Modern Web Guidance from the global baseline also removes its associated privacy default on subsequent reconciliation. Preserve equivalent protection if users retain a project-local installation.
- Removing one skill from a multi-skill repository must preserve the remaining selections. Do not remove the entire `mathwro/Skills`, Ponytail or Superpowers source merely to retire one skill.

Ordinary recommendation adoption preserves local modifications. Older defaults without proven recommendation ownership may remain user-owned. The special `recommendations apply --only skills --enforce` cleanup prompt is separate and potentially broader; it should not be presented as routine migration.

Manifest rollback also cannot restore already deleted skill directories byte-for-byte. Reapplying restores currently available upstream content, not necessarily the former revision.

Sources: `dotai_app/recommendations.py:82-180`, `dotai_app/recommendations.py:486`, `dotai_app/skills.py:246`, `docs/extending.md`.

---

## 14. Evidence and limits

**Baseline:** DotAi `09549f4`, v0.9.0 release merge, clean tracked checkout.

Upstream evidence reviewed on December 19, 2026:

| Source | Revision or release inspected |
|---|---|
| Oh My Pi | `v19.8.4`, current main `99c85c38` |
| Skills CLI | `1.11.0`, `5a666782` |
| Ponytail | `c0184881` |
| Superpowers | `522986da` |
| Matt Pocock Skills | `6634aff3` |
| Mathwro Skills | `113ce41c` |
| Emil Skills | Git tree `82d613b2` |
| Vercel Agent Skills | Git tree `18e8440f` |
| Modern Web Guidance | Git tree `f86bda73` |
| Modern Web Guidance CLI | `1.0.5`, `2dec8168` |
| RTK | `v1.4.0`, `53db0fe8` |
| Graphify | `0.9.131`, `05849b4d` |
| Context7 | Current first-party server source and published MCP package `4.9.15` |
| Microsoft Learn | Current developer and service documentation |

These revisions establish traceability, not recommended pins. Other linked first-party documentation was reviewed as rolling documentation.

All selected skill bodies were accessible. Some GitHub API directory requests were rate-limited; public source files, repository views and published package artifacts supplied the relevant evidence instead.

**Not established by this audit:** measured model-quality improvements, real-world compression savings, cross-platform installation success, effective runtime behavior in personal profiles, hosted-server instruction variants, or the user's authentication and permissions. Those would require a separately authorized execution-based evaluation.

## 15. Questions for discussion

I would resolve these in order:

1. **Should DotAi guarantee explicit consent before local commits?** If yes, the current branch skill should leave the automatic baseline. Because it is your own maintained skill, revising its upstream behavior may be preferable to removing it.
2. **Is strict TDD a defining philosophy of your stack, or an optional development methodology?** Keeping it globally requires resolving its conflict with current OMP verification instructions.
3. **Is RTK's independent tracking, recall and cross-harness usefulness important enough to justify an additional global executable integration?** Or should native OMP compression become the default after a focused comparison?
4. **Is the target user an everyday generalist or predominantly a frontend developer?** This determines whether Modern Web Guidance's mandatory lookup cost is worthwhile globally.
5. **Should Context7 supply documentation tools or also dictate when the agent must consult them?** My preference is tools without mandatory remote instructions.
6. **Should optional capabilities remain documented recipes, or should DotAi eventually offer selectable bundles?** I would start with documented recipes and native manual-skill selection rather than introduce another configuration abstraction.
7. **What is the desired installation telemetry policy?** In particular, should Skills CLI anonymous reporting remain enabled to retain its ordinary security assessments? [Correction: reporting is not required for assessments.](#skills-installation-itself-has-a-privacy-boundary)

My strongest recommendation is to separate the three compatibility corrections from the more subjective curation decisions. The former protect capabilities the stack already promises; the latter determine what kind of development environment you want DotAi to deliver.
