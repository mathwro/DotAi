# v0.9.0

Run `./dotai.py update` in a terminal to review published DotAi releases, choose curated changes and refresh your setup in one session. Your `stack.json` stays yours.

## Moving from v0.8.0

The old CLI can’t update itself. From a clean official clone on `main`, switch to the published release channel once:

```sh
git fetch origin --tags
git switch stable
./dotai.py update
```

In Windows PowerShell, use `python dotai.py update`. If you already have a local `stable` branch, fast-forward it with `git merge --ff-only origin/stable` after switching. Keep your local work intact: resolve any Git conflicts before continuing.

## What changes in everyday use

- **`status`** shows release availability, pending recommendations in your checkout, the last successful full update and targeted repair commands.
- **`update`** asks before upgrading DotAi or adopting recommendations. Accept all, some or none. Approved skill removals retire verified installed copies immediately. Routine tool updates proceed without another confirmation.
- **Update summaries** distinguish observed version changes from unchanged tools, refreshed skills and skipped dependencies. Failed operations include retry guidance.
- **`update --stack-only`** skips both offers. Scoped, non-interactive and dry-run updates also skip them. Installed dependencies still require `--include-dependencies` to upgrade.

The `stable` branch follows published releases, not every merge to `main`. Self-update only fast-forwards a clean, supported checkout to the matching release tag. It never resets local work or switches branches for you.
