# v0.10.1

## Breaking changes and migration

Run ./dotai.py recommendations apply to review MCP policy changes, then ./dotai.py apply --only mcp and restart OMP. No manual edits or --enforce needed for tracked Context7 entries with personal headers.

## Bug fixes

- fix: guard MCP policy adoption and track independently matched recommendations

## Curated stack changes

- feat: merge independent MCP recommendations and distinguish conflicts from personal settings
