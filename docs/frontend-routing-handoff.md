# Finding 7 — Frontend skill routing: handoff for a fresh agent session

**Decision: Option D.** Keep frontend expertise available globally without making every project follow a frontend workflow. The maintainer selected a lightweight `frontend-development` router, manual-only specialists and a separate review of additional specialists. This supersedes the original audit's suggestion to move Modern Web Guidance entirely out of the global stack. The design is agreed; its effectiveness is unverified. No router or visibility management was implemented during the audit.

## Assignment and boundaries

Start in DotAi. Read its repository guidance, [development guide](development.md), [configuration](configuration.md), [extension and ownership guide](extending.md) and [current baseline](../stack.example.json). The maintainer's skill repository is `../Skills/` relative to the main DotAi checkout. Follow its own instructions when working there. Check both repositories' current state before planning changes; other audit decisions may have landed independently. No prior conversation is needed.

Run Phase 1 in an isolated prototype first. Then deliver the Phase 2 candidate review separately. Report evidence and a go/no-go recommendation. Do not publish, change personal configuration, install globally into the user's home, inspect credentials or adopt new specialists. The [manual-only decision for `ponytail-review`](curated-stack-implementation-plan.md#2-development-lifecycle) depends on the visibility results; report any limits on reuse without changing review behavior. Provider/model routing is out of scope.

## Design contract

- **Skills repository:** author a short `frontend-development` skill following existing source conventions. Advertise the domain, not the entire specialist catalog. Keep task selection in the body. Prefer existing project conventions and native platform features. Select zero or one specialist by default; combine only for independent requirements. Never load the whole collection to decide. No executable dispatcher, copies of upstream guidance or universal router.
- **DotAi:** keep the existing three named upstream selections, normal refresh and ownership checks. Add the router to the existing `mathwro/Skills` selection without replacing its other names. Model manual-only visibility declaratively, not as hard-coded frontend names. This is a new capability, not an existing manifest option. Preserve the Modern Web Guidance `ompEnvironment` opt-out (`DISABLE_TELEMETRY=1`).
- **OMP:** advertise the router normally; hide the three specialists from the automatic catalog with `skills.manualSkills`. Read only the chosen `skill://<name>` body on demand. Preserve direct `/skill:<name>` invocation. Manual-only means hidden, not disabled, sandboxed or automatically invoked. A selected skill's instructions still apply. The model makes the routing decision; it is not deterministic.

Reference: [OMP discovery and manual skills](https://github.com/can1357/oh-my-pi/blob/v19.8.4/docs/skills.md#manual-only-skills). Recheck the target release. A project list can replace the user list, patterns may hide other copies, and subagent allowlists can restrict access. Check the effective session rather than trusting file presence.

## Phase 1 — Prove the existing three routes

### 1A. Establish the baseline and prototype

Record DotAi and Skills revisions, OMP version, specialist sources/revisions, model, tools and relevant non-secret settings. Use a disposable project, isolated home, OMP configuration and state, Skills CLI lock/cache and initialized explicit temporary manifest. Verify the resolved paths before writes. Do not assume `DOTAI_HOME` alone isolates other tools. Avoid unrelated session skills or project instructions that would bias the comparison.

Compare the current advertised trio against the same three hidden behind the prototype router. Use the same model, fixture and permissions, fresh conversations and identical unhinted prompts. Inspect the actual catalog and tool traces. Check that the router can read a hidden skill and its references without a user slash command. If the harness cannot do this reliably, stop rollout and report the limitation; explicit invocation is the fallback, not proof of routing.

Keep the [documentation provider setup](configuration.md#mcp-server-instructions) identical in both configurations: `documentation-research` advertised, Context7 and Microsoft Learn tools available, server instructions off. Record any higher-priority lookup rules that constrain the comparison.

### 1B. Exercise real requests

Use the expected paths to score the prototype, not as hints in the prompts. For the unavailable-specialist case, remove access in the fixture and repeat the same browser question.

| Example request | Expected prototype path |
|---|---|
| Fix a database timeout in a backend handler | No router or frontend specialist |
| Change this button color to an existing token | No specialist or web CLI; router may triage |
| Fix a label alignment using our existing layout | No specialist |
| Check browser support for a native dialog and choose fallbacks | Router → `modern-web-guidance` before implementation; reuse the result rather than querying Context7 for the same fact |
| Verify an unfamiliar React API for the project's version | `documentation-research` → Context7 for the unresolved framework question; no browser lookup |
| Verify an unfamiliar React API and browser support for a native dialog | Context7 for React, `modern-web-guidance` via the router for browser support; no duplicate research |
| Explain a dialog convention fully documented in the repository | Answer from the local guide without a remote lookup |
| Repeat the dialog question without access to `modern-web-guidance` | Use permitted official documentation or state the gap; no repeated handoff between research and routing |
| Modernize legacy browser APIs in this component | `modern-web-guidance` |
| Improve tooltip timing and interruptibility | `emil-design-eng` |
| Audit keyboard access and focus order in this form | `web-design-guidelines` |
| Improve drawer motion, then separately audit accessibility | Emil for motion; Vercel for audit, one coherent report |
| Explicitly invoke a hidden specialist by slash command | Requested body accessible without mandatory routing |

Repeat representative positive, negative and ambiguous prompts with paraphrases. Test a follow-up in the same conversation for unwanted carryover. Check a delegated task with and without specialist access, a missing specialist, a disabled reader and denied execution. Respect explicit user choices, report unavailable capabilities and proceed with safe existing tools where possible. Do not silently install missing skills or claim a check ran when it did not.

For each case trace actual skill reads, CLI commands and remote tool calls in order. Record which question each lookup answered, permission prompts, outcome and failures. Count duplicate lookups and routing loops as failures even if the answer is correct. A synthetic trace or a model saying it routed correctly is not runtime evidence.

Compare catalog estimates separately from activated content and tool output; use OMP's `/context` where available. Do not infer token savings from file sizes. Verify actual UI outcomes in an isolated browser where implementation is exercised. Only use approved model access, network and executable dependencies; report blocked cases as untested.

### 1C. Test visibility management and reversibility

Use a disposable DotAi integration prototype if needed to verify the lifecycle. Keep schema, validation, mutation and recommendation semantics aligned. Check these cases with isolated fixtures:

- Fresh setup, second identical apply, refresh and restart. Only the router is advertised among these four. Verify manual access to each specialist. Compare installed versus visible versus executable.
- Existing manual entries, wildcard patterns, project overrides, same-name collisions and unavailable settings. Preserve unrelated settings and pre-existing user intent. Avoid copying effective project settings into global configuration. Never erase a user-owned entry on rollback; report ambiguous ownership.
- Scoped runs, previews, declined or partial recommendation adoption, router installation failure and removal. Do not hide a user's existing specialists behind a missing router. Verify recovery after a failed write and restoration of the previous visibility policy. Pulling a release does not migrate an existing `stack.json`.
- Confirm telemetry opt-out in the actual child process without logging environment contents. Test conflicting inherited/project defaults and a missing Node runner. Hidden skills still carry installation risk; Google's separately distributed CLI can download code on invocation. Do not grant blanket execution permission.

**Gate:** recommend rollout only if catalog visibility, explicit invocation, positive and negative routing, privacy and reversible configuration are demonstrated. Report observed counts by case, misroutes, cost tradeoffs and untested environments. Repeat inconsistent cases and explain limitations rather than claiming universal reliability. If no improvement over the baseline is demonstrated, retain current defaults. Include the smallest proposed cross-repository change, release order (router available before dependent recommendations), adoption and rollback instructions.

## Phase 2 — Separate specialist review, not automatic promotion

After evaluating Phase 1, use [project-scoped recommendations](project-skills.md) and the [curation brief](curated-stack-review.md). If routing failed, keep candidates project-scoped and report whether any still fill a concrete gap. Do not expand the prototype to make Phase 1 pass.

Review Impeccable for product flows and dashboards, Taste for marketing art direction, Brandkit for identity boards, and Emil's `choreograph` for coordinated entrances. Compare browser tooling against working native OMP browser support. Include other candidates only for demonstrated gaps. Choose one design authority per task.

Inspect current upstream descriptions, bodies, referenced assets and executable paths. Record revisions, prerequisites, permissions, downloads, hooks, telemetry, data sharing, ongoing maintenance and conflicts. Hidden installation does not remove these costs. For each candidate compare doing nothing, existing specialists, project-local installation and manual-only global routing. Give an example prompt, exclusion case, expected benefit, regression and disposition. Require separate approval for additions or executable trials.

**Return to the maintainer:** Phase 1 evidence and verdict, then a distinct Phase 2 decision table and open questions. State exactly what was tested, what was not, and what, if anything, remains in either checkout. Leave adoption to the maintainer.
