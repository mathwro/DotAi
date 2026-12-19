# v0.8.0

## Breaking changes and migration

Replace `dotai.py install` and `dotai.py sync` with `dotai.py apply`. Use `dotai.py plan` to preview changes, or `dotai.py plan update` before updating. Replace the old recommendation flags with `dotai.py recommendations apply` (add `--only skills` for skills alone). Existing stack.json files are preserved. Review and adopt the new installer recipes, then run `dotai.py apply` to install missing components or `dotai.py update` to refresh installed tools.

## Security

- Verify Linux OMP and uv installers and resolve RTK once (#50)

## Bug fixes

- Preserve package upgrade failures and monitor upstream installers (#51)

## Curated stack changes

- Document the curated stack review handoff (#52)
- Simplify stack management with plan, apply and curated recommendations (#47)

## Improvements

- Prepare releases manually and publish tested release merges (#53)
- Verify GitHub CLI APT keys and notify maintainers of rotations (#49)
- Keep Scoop policy process-local and reject incomplete bootstrap downloads (#48)
