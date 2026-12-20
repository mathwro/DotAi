# Curated stack implementation plan

**Status at DotAi `cb38c2a`:** the approved changes are integrated on local `main`, not released. The lifecycle and research skills are [published upstream](https://github.com/mathwro/Skills/tree/66a889dd9a4fff79504bf8461dba93926dba05cd/skills). Four investigations remain open; none is a prerequisite for releasing the integrated changes.

The [v0.9.0 audit](curated-stack-audit-09549f4.md) records the original evidence and proposals. The decisions below supersede those proposals. Finding numbers refer to the decision sequence, not audit section numbers. For current behavior use the [tracked baseline](../stack.example.json) and [configuration guide](configuration.md); for existing installations use the [staged upgrade](configuration.md#upgrading-from-v090).

## 1. Compatibility fixes

| Finding | Decision | Effect on existing installations |
| --- | --- | --- |
| 1 — [Hide Secrets](configuration.md#omp-hide-secrets) | Require OMP 19.4.2 or newer in the recommended recipe. Set `secrets.enabled` to `on`. `doctor` checks the effective mode for recognized managed commands. Redaction is not sandboxing. | Correct or adopt the recipe **before refreshing**. Declining all recommendations still runs the old command. Preserve deliberate `auto`, `off` or unmanaged choices. |
| 2 — [Skills runtime](configuration.md#skills-cli-prerequisites) | Require Node.js 22.20.0 or newer and working `npx` for Skills CLI operations, independently of web skills. | The check applies without adopting a new manifest. Existing dependencies still require explicit opt-in for updates. |
| 3 — [MCP discovery](configuration.md#configuration-safety) | Match effective global OMP connections. Ignore foreign home files, project-only entries and shadowed connections. Preserve aliases, authentication and explicit targets. | A previously healthy server can now be missing. Review conflicts before applying; DotAi does not copy credentials from other tools. |

## 2. Development lifecycle

The [development workflow](extending.md#development-workflow) uses published skills, not repository instructions installed into other projects.

- **4 — Branches and commits:** keep `choosing-branch-structure` global. Prefer the smallest reviewable structure and verified local milestone commits. Honor explicit no-commit instructions, including for delegates. Publishing and rewriting history require separate approval.
- **4, 9A, 12B — Finalization:** `finalize-branch` replaces `commit-and-document`. A readiness question requests assessment only. A preparation request covers committed and pending changes against the correct base, relevant documentation, review, verification and remaining intended commits.
- **5, 12A — Testing and debugging:** `pragmatic-testing` replaces strict global `test-driven-development`. `pragmatic-debugging` covers difficult investigations instead of installing Systematic Debugging. Retain `verification-before-completion` and `receiving-code-review`.
- **9A, 9B — Review and authoring:** keep `ponytail` and `ponytail-review` available. Manual-only review remains conditional on the frontend visibility experiment. Keep `grilling` and `writing-for-agents`; leave `writing-skills` and specialized validation to explicit project-local use.

### Independent review policy

Use targeted self-review for small, low-risk changes. Substantial changes require an independent native `reviewer`. Material changes to authentication, permissions, credentials, sensitive data, executable installation, deployment or external trust require a separate `security-reviewer` regardless of size. Both requirements can apply. Ordinary `/review` is not a substitute for the specialist.

Check effective definitions and delegation permissions where observable. Supply the actual change evidence; do not assume shell access. Report unavailable, untrusted or incomplete reviews as missing coverage. The [weekly compatibility check](development.md#upstream-drift-check) monitors bundled contracts, not local availability or model quality. Isolated OMP 19.8.4 checks showed that a disabled specialist disappeared, a project definition could replace it and a zero depth limit removed delegation. No security-reviewer routing override was added.

## 3. Stack integration

**Skills.** Review `mathwro/Skills` and `obra/superpowers` together. The former still publishes `commit-and-document` so older manifests can refresh by exact name. Retirement needs a separate migration decision. Restoring an old selection does not remove newly installed, now undeclared copies.

**10A, 10B — [Documentation providers](configuration.md#mcp-server-instructions).** Keep Context7 and Microsoft Learn global. Pair `instructions: false` on both with `documentation-research`, which starts from repository evidence. The policy removes server instruction blocks, not tool descriptions or higher-priority requirements. Omitting the field leaves the installed policy alone.

Isolated OMP 19.8.4 sessions retained all five tools. Both configurations completed four tasks correctly twice each (16 runs total). The previous setup made 10 documentation calls and the new setup made 11. The reason for the change is control over guidance, not demonstrated call savings. Verify the research skill before adopting the MCP changes.

## 4. Evidence and remaining decisions

### Completed comparisons

- **6 — [RTK](configuration.md#optional-rtk): optional CLI and optional automatic rewriting.** Four macOS rounds compared OMP 19.8.4 and RTK 1.4.0. Across 13 warm commands, adding rewriting cut visible output from 6,883 to 5,828 tokens. Recovering omitted Git and test details reversed the result: 6,925 tokens with native OMP versus 10,640 with both filters. A verbose Go failure still benefited. Use the [separate recipe](../stack.rtk.json); removing declarations does not unregister an extension or uninstall the binary. [Method](rtk-handoff.md) · [Repeat comparison](rtk-handoff-prompt.md).
- **11 — [Installer privacy](configuration.md#installer-privacy-and-security-assessments): disable usage telemetry, not ordinary assessments.** Managed installs and refreshes pass `--no-telemetry`, including with older manifests. Existing environment opt-outs remain effective. Modern Web Guidance keeps its separate runtime protection. The [assessment API](https://www.skills.sh/docs/api) did not establish the assessed revision for a downloaded skill. Defer centralized monitoring; the weekly check watches CLI compatibility, not security verdicts. [Method](security-monitoring-handoff.md) · [Reassess coverage](security-monitoring-handoff-prompt.md).

**Separate decision:** structured installer warnings are not enabled. The investigated JSON mode also changed partial-selection failure behavior. Review installation semantics and safe diagnostics before adopting it. A successful install is not proof of a clean assessment.

### Open investigations

Start each in a fresh session using its prompt. Use isolated fixtures and approved access, report evidence and limits, and stop for discussion before changing defaults.

| Finding | Assignment | Decision pending |
| --- | --- | --- |
| 13 — LSP | [Prompt](lsp-handoff-prompt.md) · [Brief](lsp-handoff.md) | Separate missing project markers from missing executables and runtime failures. Compare diagnostics, project setup and optional or global servers. |
| 8 — Graphify | [Prompt](graphify-handoff-prompt.md) · [Brief](graphify-handoff.md) | Verify working LSP on each fixture before scoring. The full LSP study need not finish first. Evaluate Graphify and uv separately; retain both for now. |
| 7 — Frontend | [Prompt](frontend-routing-handoff-prompt.md) · [Brief](frontend-routing-handoff.md) | Prove selective routing, direct invocation and reversible visibility before hiding skills. Assess additional specialists separately. |
| 12B — Reviewer routing | [Prompt](security-reviewer-routing-handoff-prompt.md) · [Brief](security-reviewer-routing-handoff.md) | Compare inherited routing with an isolated `@slow` override. Retain inheritance pending measured benefit and approval. Keep configuration optional and post-authentication. |

## 5. Adoption and release gates

The [upgrade and rollback guide](configuration.md#upgrading-from-v090) covers new defaults versus user-owned `stack.json` files. Isolated checks covered fresh initialization, tracked, customized and untracked prior manifests, partial adoption, declined cleanup, repeat application and restoration. Five-platform previews are not native installation tests.

Before publication:

1. Review the integrated changes against v0.9.0, including remaining risks and independent review coverage. Use [isolated verification](development.md#verification), not a personal stack.
2. Obtain approval to push and check the Ubuntu, Windows and macOS CI results. Record any remaining installation gaps, including WSL and Arch.
3. Follow the [release workflow](development.md#publishing-a-release). Review the generated notes on the release branch, including the Hide Secrets prerequisite, staged migration, privacy limits, RTK choices and rollback. Confirm publication separately.
