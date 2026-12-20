# Finding 8 — Should DotAi recommend Graphify globally?

**Decision: Option D, evaluate before changing defaults.** This is an independent investigation for a fresh agent session. The maintainer has not approved removing Graphify or uv, shipping a new skill, or indexing personal projects. Return a decision report in chat. Leave the stack unchanged.

## Phase 1 — Establish the baseline and boundaries

Start in DotAi. Read repository guidance, [the current baseline](../stack.example.json), [Graphify configuration](configuration.md#optional-graphify) and [the review brief](curated-stack-review.md) for curation criteria. The original audit was source-only; this assignment specifically requests isolated experiments, not personal stack reconciliation. Record the actual OMP, model, Graphify, uv and Python versions and fixture revisions. Check current [Graphify upstream](https://github.com/Graphify-Labs/graphify) behavior before running it. Distinguish the `graphifyy` distribution from the `graphify` executable.

DotAi supplies the CLI through uv, not an automatically generated graph, Pi skill, guard, Git hooks or MCP service. OMP already offers search, LSP and specialist agents. Test whether a persistent graph adds enough value beyond those tools to justify installation, maintenance and routing.

Use trusted public or synthetic repositories in disposable copies. Isolate home, configuration, state, caches, tool environments and generated artifacts. Avoid inherited provider credentials in Graphify subprocesses; use only approved model access for OMP. Do not inspect credentials. Obtain permission for any necessary downloads, paid calls or indexing outside disposable fixtures. Never install hooks, start persistent services or enable semantic/cloud extraction. Ordinary Graphify commands can refresh existing integrations; verify the current opt-outs before use (audit identified `GRAPHIFY_NO_AUTO_REFRESH=1` and `GRAPHIFY_BACKEND=none`). Use explicit `graphify extract . --code-only` within the isolated copy. If isolation or an essential runtime is unavailable, state the limitation rather than substituting a hypothetical result.

## Phase 2 — Compare three approaches

| Arm | What the agent gets | Question |
|---|---|---|
| A — Native | OMP source search, available LSP and specialist agents; no Graphify | How well does the current harness solve the task unaided? |
| B — Graph-assisted | Same tools plus an up-to-date code-only graph and explicit direction to query it, then check source | Does a prepared graph improve the answer? |
| C — Selective | Same tools and a temporary `codebase-architecture` skill, without telling the agent which tool to choose | Does automatic selection capture the benefit without imposing it on routine work? |

Prototype C only in the isolated test environment. The eventual skill owner would be `../Skills/`, not DotAi. Prefer native tools for local fixes, symbol references and renames. Consider a graph for broad dependency paths, coupling, unfamiliar architecture or cross-module impact. Check freshness against the actual working tree, including uncommitted changes. Ask before generating or refreshing artifacts; if declined, stale, unavailable or unreliable, use source exploration. Verify important conclusions against source. The graph is evidence, not ground truth. Do not copy the upstream broad Pi workflow.

### Workload and controls

Before scoring, run the [Finding 13 LSP preflight](lsp-handoff.md) outside timed sessions on each fixture and relevant language. Confirm that OMP resolves a known definition and cross-file references to the expected locations. Record server version, root and results. Match server availability and cache conditions across all three arms. If a probe fails, correct the isolated setup and retry or report that fixture separately as degraded; do not use it to claim an advantage over functioning native navigation. The full LSP investigation need not finish first.

Choose small, medium and large fixtures with meaningful differences in module count and structure. Report sizes, languages and language-server availability. Before trials, establish a private answer key from source for each question: expected files, dependency edges, paths, known non-edges and acceptable uncertainty. Keep it out of agent context. Use the same revision, task wording, model, budget, tool permissions and delegation policy across arms, varying only the intervention. Use fresh sessions, rotate order, repeat ambiguous results and report trial counts. Keep generated data out of native search results.

| Task | What to check |
|---|---|
| Locate a typo, local validation bug or direct callers | Correct source locations; C should avoid indexing and graph calls |
| Explain an unfamiliar subsystem from entry point to storage | Correct path, intermediate modules and source evidence |
| Plan a shared-interface change across modules | Identify actual consumers, missed dependencies and plausible but false links |
| Find coupling or explain an indirect dependency | Distinguish direct, transitive and unsupported relationships |
| Ask follow-up questions about the same revision in fresh sessions | Measure reuse without carrying conversation history forward |

Measure first-use installation, initial indexing, graph size and subsequent queries separately. For stale trials, change a known dependency in a disposable copy without rebuilding, including an uncommitted edit. Compare answers against the changed source. Measure refresh time and whether stale claims survive. Exercise C with a missing graph, absent executable, denied indexing and failed extraction. Record whether it falls back safely, not just whether the tool exits successfully.

## Phase 3 — Score and decide

For each arm and fixture report correct assertions, missed edges, false edges, unsupported conclusions, source citations, tool calls (including delegated work), model-visible input/output tokens or clearly labeled estimates, and elapsed time to a correct answer. Report unsuccessful runs separately. For C also report expected versus actual route, unnecessary invocations and approval prompts. Keep one-time installation, cold indexing, repeated queries and maintenance costs distinct. Estimate the number of repeated tasks needed to recover initial cost only if comparable measurements support it. Do not confuse artifact bytes with tokens or faster wrong answers with wins.

Return the workload, reproducible procedure, measured comparison, failures, limitations and a recommendation:

- **Keep globally with selective guidance** only if broad investigations improve materially without sacrificing correctness, routine work stays lightweight, and stale or missing graphs are handled safely.
- **Make optional** if gains are restricted to repeated work in large projects, routing is unreliable, or upkeep outweighs benefits. Explain how interested users retain the CLI and explicit code-only extraction.
- **Defer** if evidence is insufficient. State which comparison remains unresolved. Separate the value of the graph itself (A versus B) from that of the router (B versus C).

Assess uv independently: it has other Python tooling uses. Keep its dependency update policy if retained, and never recommend removing it underneath a retained Graphify recipe. Describe fresh-install effects, existing user-owned manifests, recommendation adoption, cleanup and restoration. Removing a tool declaration does not uninstall binaries or delete project data. Remove only experiment-owned temporary artifacts. Stop for maintainer discussion before production changes.
