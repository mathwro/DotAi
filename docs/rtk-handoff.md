# Finding 6 — Does RTK improve OMP shell output?

**Repeat study, not pending adoption.** The [first comparison](curated-stack-implementation-plan.md#completed-comparisons) led to making both the CLI and automatic rewriting optional. Repeat when OMP minimization, RTK behavior or the target workload changes. Compare the [native baseline](../stack.example.json) with the [opt-in recipe](../stack.rtk.json). Read repository guidance and the [migration instructions](configuration.md#optional-rtk). Return a report in chat, not a production change.

## Phase 1 — Prove which mechanisms run

Record platform, shell, OMP and RTK versions. Check the matching [OMP](https://github.com/can1357/oh-my-pi) and [RTK](https://github.com/rtk-ai/rtk) releases for configuration, rewrite behavior, local storage and telemetry. Use trusted synthetic fixtures, temporary homes, OMP profiles, caches, Git repositories and RTK state. Keep credentials, personal history and live services out of the experiment. Obtain approval for downloads or paid calls. Do not initialize integrations in the real home, change the host shell or bypass harness controls.

Use the same OMP Bash tool path for each arm. Reproduce DotAi's Pi extension recipe only in isolation; do not substitute another agent integration. Verify actual executed commands and resulting tool output, not merely registration. Distinguish an explicit `rtk` prefix imposed by session guidance from automatic rewriting. If the harness prevents isolation, report the affected comparisons as unmeasured.

| Arm | Native minimizer | RTK rewrite | Purpose |
|---|---|---|---|
| A | Off | Off | Unfiltered reference; record remaining tool truncation separately |
| B | On | Off | Native baseline |
| C | Off | On | RTK contribution alone |
| D | On | On | Current combined setup |

Capture raw stdout, stderr and exit status independently for ground truth. Use a known rewrite-eligible command and an untouched control. Record whether each filter actually ran; two enabled mechanisms do not imply double compression.

## Phase 2 — Compare useful information

Use identical small, deterministic inputs across arms. Include Git status, diff and history; passing and failing tests; compiler and lint errors; offline package operations; directory listings; and disposable container output if available. Include long output with a decisive diagnostic near the middle, paths with spaces, a nonzero exit and an unsupported command. Use no untrusted scripts or external package operations. Mark replayed output separately from real command execution.

Before each trial define the facts needed to act: changed paths, relevant lines, test identities, failure cause, counts and exit status. Keep the answer key outside agent context. Compare model-visible results to those facts. Try recovering missing details through the supported artifact or recall path and count additional calls, time and context. Distinguish an original process stream from an artifact captured after rewriting.

Use fresh equivalent sessions, the same model and permissions, rotate arm order and repeat paired trials. Separate cold and warm timings. Report per workload: trial count, median elapsed time and spread, visible tokens or labeled estimates, correct and missing facts, misleading summaries, exit-code mismatches and recovery cost. Inspect only experiment-owned tracking and recall data for retained content and cleanup. Do not substitute RTK's reported savings for measured results.

## Phase 3 — Return a decision

Lead with D versus B. Explain C versus A and any interaction between filters. Treat a changed exit status or unrecoverable critical diagnostic as a blocker for the affected workflow. Recommend restoring automatic integration by default only for repeatable material gains without correctness loss. If benefits are confined to explicit commands, analytics or other harnesses, assess CLI-only use. Keep installation optional if native results are comparable or evidence is weak.

Give reproducible settings, results, limitations, platform coverage and a migration and rollback outline. Distinguish package management, Pi initialization, OMP registration, source files and retained data. Removing a recommendation does not unregister an extension. Preserve independent Pi use and user extensions. Clean up experiment-owned artifacts only. Stop for discussion before changing defaults or adding permanent benchmark infrastructure.
