# Finding 13 — Reliable language navigation in OMP

**Option E: investigate before adopting anything.** Determine which failures DotAi can prevent, which require project setup and which belong upstream. Compare documentation or diagnostics alone with a small global baseline plus optional language bundles. No server, bundle or configuration change is approved. Return a decision report in chat.

Read repository guidance, [the baseline](../stack.example.json), [configuration](configuration.md) and [implementation plan](curated-stack-implementation-plan.md). On the audited macOS checkout, OMP 19.8.4 had LSP enabled but reported no configured servers. A symbol request on `dotai_app/cli.py` reported missing Python root markers; none of the built-in Python navigation executables were on PATH. These are separate obstacles, not proof of what failed in other sessions.

Use synthetic fixtures or disposable copies of trusted source, isolated homes, caches, tool paths and OMP profiles. Keep personal configuration, repositories, credentials and `stack.json` untouched. Do not copy secrets or run untrusted project code. Obtain approval before downloads, paid calls or machine-wide operations; prefer temporary installs. Remove only experiment-owned artifacts. If a runtime or platform is unavailable, state the gap rather than simulating a pass.

## Phase 1 — Classify failures

Record OMP version, OS, launch directory, active profile type, project layout and server versions. Compare the installed release with current upstream [configuration](https://github.com/can1357/oh-my-pi/blob/main/docs/lsp-config.md), [definitions](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/lsp/defaults.json) and [file-specific discovery](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/lsp/config.ts). Use sanitized supplied errors if available. Separate tool disabled, marker missing, binary missing or shadowed, startup failure, indexing timeout, stale cache, unsupported action and incorrect symbol position. Distinguish a valid empty result from an unavailable server.

In a DotAi-like Python fixture vary marker and executable independently: neither, marker only, executable only, both. Compare startup status with a real file lookup. Test a nested package from the monorepo root and package directory, project-local versus PATH resolution, virtual environments, disabled local discovery and reload after changes. Record the smallest correction for each observed failure. Do not raise global timeouts to hide discovery problems.

## Phase 2 — Compare server candidates

Evaluate Pyright versus ty, TypeScript Language Server with TypeScript through 6 versus native TypeScript 7 where available, HTML/CSS/JSON servers and YAML. Assess Bash and Markdown separately. Investigate .NET compatibility, including OmniSharp, and optional Go, Rust, C/C++, Java, Docker, Terraform and framework-specific tooling. Distinguish navigation servers from linters. For each candidate report supported operations, runtime dependencies, trusted distribution and update path, platform availability, conflicts with project versions and evidence for global, optional, project-only or deferred status. Separate documented capabilities from measured results.

## Phase 3 — Design the smallest integration

Separate managed executable health, an explicit project readiness check and an opt-in functional test. Ordinary health checks must not launch project binaries or workspace diagnostics. Prefer OMP's own discovery evidence over duplicating its registry. Consider conventional project metadata versus a scoped `.omp/lsp.json` override for markerless projects; demonstrate the effect on a disposable DotAi copy. Avoid universal `.git` markers. Preserve profile and project overrides, local dependency precedence and choices about `lsp.projectConfig`, `lsp.localBinaries` and `lsp.workspaceDiagnostics`.

Propose actionable diagnostics, package ownership and update policy, upstream drift signals, first installation, existing manifest adoption, decline, cleanup and restoration. Windows package management uses Scoop. Describe any required OMP changes separately. Do not implement the proposal in the checkout.

## Phase 4 — Prove functionality

Use a known definition, a cross-file caller, a same-named unrelated symbol and a deliberate diagnostic. Check actual OMP results against expected locations, not just exit status. Test hover, definition, references, diagnostic detection and clearing, and rename preview without writes. Verify restart and full configuration reload. Record unsupported operations separately. Repeat cold and warm runs; report trial counts, failures, latency, disk footprint and memory where measurable. Keep timeouts and fixture revisions comparable.

Cover macOS, native Windows, Ubuntu, Ubuntu-based WSL and Arch. Return a platform-by-server matrix, reproducible steps, sanitized failure evidence, tradeoffs and recommended next decisions. For [Graphify](graphify-handoff.md), supply a repeatable preflight: verify definition and cross-file references against a known answer on each actual benchmark fixture. Status alone is insufficient. Stop for maintainer review before production changes.
