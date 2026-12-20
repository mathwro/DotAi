# v0.10.1

DotAi can now offer `instructions: false` for a tracked Context7 server without replacing your personal authentication headers. No breaking changes.

## Upgrading from v0.10.0

After updating DotAi, review the proposed changes. If you already adopted the policy, there’s nothing to reapply.

```sh
./dotai.py recommendations apply
./dotai.py apply --only mcp
```

Restart OMP after applying changes. In PowerShell, use `python dotai.py` instead of `./dotai.py`. You don't need `--enforce` to keep personal headers; it can replace the entire server entry.

Coming from v0.9.0? Follow the [staged upgrade guide](https://github.com/mathwro/DotAi/blob/v0.10.1/docs/configuration.md#upgrading-from-v090) first.

## Other fixes

- Recommendation previews and status distinguish available updates, preserved settings and conflicts. Previews only label instruction policies that change.
- DotAi blocks incompatible instruction policies across aliases, including when you accept only part of a proposal.
- Matching destinations and manually adopted settings no longer cause unnecessary conflicts on later reviews. Explicit recommendation adoption can record a match without rewriting your manifest.
