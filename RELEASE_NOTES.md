# v0.10.0

## Breaking changes and migration

**Before updating from v0.9.0**, back up your stack, OMP settings, MCP configuration and edited skills. Check the [staged upgrade and rollback guide](https://github.com/mathwro/DotAi/blob/v0.10.0/docs/configuration.md#upgrading-from-v090). OMP 19.4.2 and newer reject `secrets.enabled true`. Declining curated changes still refreshes the old stack. Adopt the compatible Oh My Pi recipe first, then verify `documentation-research` before disabling MCP server instructions.

- fix: require OMP 19.4.2 and verify Hide Secrets during migration
- fix: surface partial skill migrations when MCP instructions are suppressed

## Bug fixes

- fix: preserve stored MCP activation and honor independent primary overrides
- fix: omit self-update notices for standalone recipes
- fix: isolate skill runtime failures by installer PATH and check each in doctor
- fix: honor native MCP overrides and reject repairs that shadow healthy connections
- fix: keep independent drift checks and summaries running during source outages
- fix: constrain standalone RTK reconciliation to declared sections
- fix: disable Skills install telemetry without forcing assessment policy
- fix: reconcile shared MCP constraints and ignore shadowed providers
- fix: scope global MCP matching to native OMP user files
- fix: check Node and npx before managed Skills CLI operations

## Curated stack changes

- docs: require project scope, clarify installer privacy and refine routing and RTK guidance
- docs: align finalization, project skill installs and contributor guidance with the baseline
- docs: record curated stack decisions and separate open investigations from repeat studies
- docs: verify replacement skills before MCP adoption and clarify rollback
- ci: tolerate formatting changes in Skills privacy checks
- feat: make RTK opt-in and monitor optional recipes and Skills privacy
- ci: detect changes to the published Skills CLI Node requirement

## New features

- feat: retain retired packages and extensions as personal selections
- feat: pair documentation research with tools-only Context7 and Microsoft Learn defaults
- feat: manage explicit MCP server instruction policies without repurposing shared aliases
- feat: recommend branch finalization and pragmatic testing and debugging

## Improvements

- ci: flag early MCP activation bypasses and share platform names
- ci: verify reviewer metadata, child permissions, reporting and model selection
- ci: monitor bundled OMP reviewer contracts and delegation
- docs: guide staged adoption and rollback from v0.9.0
- ci: monitor OMP connection equivalence alongside discovery
- ci: monitor upstream OMP MCP discovery assumptions
