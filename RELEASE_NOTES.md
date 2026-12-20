# v0.10.0

**Upgrading from v0.9.0? Check Hide Secrets before running `update`.** OMP 19.4.2 and newer reject `omp config set secrets.enabled true`. Declining all curated changes still refreshes your existing stack and runs that command.

New installations use OMP’s native shell output handling and keep documentation tools available without adding server instructions to every prompt. Existing installations keep their own `stack.json`. You choose which recommendations to adopt.

## Before you upgrade

- Back up `stack.json`, OMP settings, MCP configuration and edited skill directories. A refresh can overwrite local edits, and accepting a retirement can remove installed copies immediately.
- Check `node --version` and `npx --version` in the shell that runs DotAi. Skill installation, refresh and cleanup require **Node.js 22.20.0 or newer and a working `npx`**. Normal updates skip installed dependencies. On Ubuntu 24.04 and corresponding WSL distributions, activate a compatible Node.js version before continuing.
- Check the Oh My Pi `configure` step in `stack.json`. If you customized the recipe, lack a tracked baseline or might skip guided review, [correct the recipe manually](https://github.com/mathwro/DotAi/blob/v0.10.0/docs/configuration.md#omp-hide-secrets) before updating. Replace the obsolete `true` argument with `on` and require OMP 19.4.2 or newer. Preserve deliberate `auto`, `off` or unmanaged choices.

## Upgrade from v0.9.0 in stages

In Windows PowerShell, use `python dotai.py` instead of `./dotai.py`.

1. **Upgrade DotAi and OMP first.** Run `./dotai.py update` in a terminal and accept the DotAi upgrade. For the unchanged, tracked v0.9.0 recipe, choose `e` (each) when the command restarts. Accept only the Oh My Pi update and postpone the rest. If you cannot confirm the replacement, press Ctrl+C during review to stop before refresh. Run `./dotai.py doctor` and resolve any Hide Secrets or installer failures before continuing.
2. **Adopt the workflow skills.** Run `./dotai.py recommendations apply --only skills`. Review `mathwro/Skills` and `obra/superpowers` together to avoid conflicting testing guidance. Confirm `documentation-research` appears in both `skills` and `checkSkills` for `mathwro/Skills` in `stack.json`.
3. **Verify the replacement guidance.** Run these commands in order. If any fails or the last check does not report `OK` for `mathwro/Skills`, leave the MCP changes pending.

   ```sh
   ./dotai.py plan --only skills
   ./dotai.py apply --only skills
   ./dotai.py status --only skills
   ./dotai.py status --only skills --target documentation-research
   ```

4. **Review the remaining changes.** Run `./dotai.py recommendations apply` and choose `e`. Accept the Context7 and Microsoft Learn changes if you want their tools without server-provided instructions. Decide separately whether to keep RTK.
5. **Apply and check.** Review `./dotai.py plan`, run `./dotai.py apply`, restart OMP and run `./dotai.py status`. Repeat the plan to check for unexpected writes.

## Choose how to use RTK

RTK is optional for new installations. Upgrading does not turn off existing command rewriting.

- **Keep automatic rewriting:** Answer `k` for both the RTK package and extension to keep them as personal selections without repeated removal prompts. Answer `n` to decide later.
- **Keep the CLI only:** Keep the package, remove its `configure` field and remove the extension declaration. Run commands explicitly, for example `rtk git status`.
- **Stop managing RTK:** Answer `y` to both removal prompts. This does not uninstall the binary or delete history.

For either option without rewriting, [unregister the extension separately](https://github.com/mathwro/DotAi/blob/v0.10.0/docs/configuration.md#optional-rtk). Back up OMP’s global settings and the Pi extension, remove only `~/.pi/agent/extensions/rtk.ts` from the global `extensions` list, restart OMP and check `omp config get extensions --json`.

## What changes in everyday work

- `choosing-branch-structure` guides branch selection and small, verified local commits. `finalize-branch` replaces `commit-and-document` in the recommendations. Ask “Is this ready to release?” for an assessment, or “Get this ready to release” to check the whole change, update documentation and commit verified work. Neither request authorizes publication.
- `pragmatic-debugging` helps isolate unclear failures. `pragmatic-testing` selects checks based on what changed and what could break, replacing the global requirement to follow strict test-driven development.
- `documentation-research` starts with local evidence, then uses Context7 for version-sensitive third-party questions or Microsoft Learn for Microsoft products. Setting `instructions: false` leaves the tools available.

## Reliability and privacy

These checks apply even if you keep your current manifest:

- Global MCP health uses OMP’s native user files, activation overrides, platform filters and connection priority. Project-only entries and other tools’ home configurations no longer count. Review `./dotai.py plan --only mcp` before repairing newly missing servers. DotAi does not import credentials from those files.
- `doctor` checks each installer PATH. A failed runtime no longer blocks sources using a working PATH.
- DotAi opts out of Skills CLI usage telemetry during managed installs and refreshes. Downloads and security assessments can still send public identifiers. To suppress ordinary assessment requests too, set `DISABLE_TELEMETRY=1` or `DO_NOT_TRACK=1` in the environment running DotAi. OMP’s Hide Secrets redacts supported content sent to model providers; it does not sandbox tools.

## Roll back adopted changes

Restore your previous selections from the backup taken before the first review, preserving later edits and a compatible Hide Secrets recipe. Preview `./dotai.py apply --only skills --update-skills --dry-run` before repeating it without `--dry-run`. A refresh fetches current upstream content; restore saved skill directories for exact versions. Check for leftover skills and RTK registrations separately.

Restore MCP settings from your backup or explicitly re-enable server instructions and reconcile. Removing `instructions` from the manifest alone does not undo the installed setting. Restart OMP and run `./dotai.py status`. See the [rollback guide](https://github.com/mathwro/DotAi/blob/v0.10.0/docs/configuration.md#roll-back-the-migration) for details.
