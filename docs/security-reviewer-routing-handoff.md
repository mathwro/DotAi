# Finding 12B — Should OMP's security reviewer use `@slow`?

**Decision: keep inherited routing pending evidence and approval.** The [finalization workflow](curated-stack-implementation-plan.md#independent-review-policy) requires separate specialist review for material security changes. Decide whether explicitly routing the bundled `security-reviewer` to `@slow` improves that review over inherited routing. Keep the agent definition and review policy fixed. Return a report in chat.

Read repository guidance, [implementation plan](curated-stack-implementation-plan.md), [configuration guide](configuration.md), [routing catalog](../routing-recommendations.json) and [routing implementation](../dotai_app/routing.py). Check the tested OMP release against [agent discovery](https://github.com/can1357/oh-my-pi/blob/main/docs/task-agent-discovery.md) and the [bundled specialist](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/prompts/agents/security-reviewer.md). Record revisions and distinguish released behavior from upstream main.

## Phase 1 — Verify actual dispatch

Use an isolated OMP profile, temporary manifest, synthetic catalog and disposable fixtures. Never inspect credentials, copy personal settings, apply routing to a real profile or change repository files. Use only approved model access and obtain approval before paid calls or downloads. If isolated model access is unavailable, complete the source and fixture analysis and mark live performance unknown.

Trace the effective agent definition, allowed delegation, model precedence and fallback. Distinguish ordinary `/review` from explicit specialist dispatch. Check tool and MCP access separately. Test missing, disabled and same-name overridden agents using trusted temporary definitions. Verify the proposed finalization request supplies the correct base, change evidence and intended paths, including committed changes and outstanding work, without depending on specialist shell access. Flag missing coverage rather than treating an unavailable reviewer as approval.

## Phase 2 — Compare paired reviews

Run A with the bundled specialist and no operator override for it. Run B with only a temporary `security-reviewer` override to `@slow`. Keep parent model, provider availability, effort settings, permissions, prompts, change scope and output budget otherwise identical. Record actual resolved model and effort, fallback, elapsed time and usage for each run. A role name does not prove a distinct model. Report identical routes as equivalent exposure; exclude unexpected fallback from distinct-model comparisons.

Use benign synthetic changes with explicit policy requirements and a private scoring key. Include correct and deliberately noncompliant examples of permission declarations, placeholder-only logging policy and credential-reference configuration, plus unrelated changes, unchanged controls and a previously reviewed revision with a small follow-up. No real systems, credentials, exploit testing or network targets. Assess whether the reviewer identifies documented policy mismatches, cites the right locations, avoids unsupported claims and accurately states coverage. Keep the answer key out of model context.

Use fresh sessions, rotate order and repeat pairs within approved limits. Report trial counts, confirmed and missed policy mismatches, false positives, location accuracy, coverage gaps, confidence, latency spread, tokens and cost where known. Separate measured charges from estimates and unknown subscription costs. Report provider limitations and inconclusive results rather than generalizing from one model pair.

## Phase 3 — Recommend policy and monitoring

Prefer inheritance if quality is comparable or evidence is insufficient. Recommend a scoped override only for reproducible material improvements worth the cost and delay. Explain failure behavior when `@slow` is unresolved or unavailable. Show how a future change would preserve operator choices and unrelated routes, remain optional and post-authentication, and support preview, status, repeat configuration and rollback. No provider discovery or routing writes during ordinary apply or update.

Compare observations with the [existing upstream reviewer check](development.md#upstream-drift-check). Report any gaps, distinguishing upstream changes from profile-specific overrides. Record missing review coverage explicitly; a passing source check does not establish local dispatch. Return reproducible settings, results, untested cases and a recommendation. Clean up experiment-owned state and stop before changing the catalog, agents or defaults.
