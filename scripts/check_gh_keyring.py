"""Prepare a GitHub CLI APT keyring review, never install or import keys."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import urlopen


KEYRING = Path(__file__).resolve().parents[1] / "installers/githubcli-archive-keyring.gpg"
KEY_URL = f"https://cli.github.com/packages/{KEYRING.name}"
GUIDE = "https://raw.githubusercontent.com/cli/cli/trunk/docs/install_linux.md"


def fetch(url: str) -> bytes:
    with urlopen(url, timeout=30) as response:
        data = response.read(1_048_577)
    if not data or len(data) > 1_048_576:
        raise ValueError(f"Empty or oversized response from {url}")
    return data


def fingerprints(data: bytes) -> set[str]:
    with tempfile.TemporaryDirectory() as home:
        result = subprocess.run(
            ["gpg", "--no-options", "--homedir", home, "--batch", "--with-colons", "--show-keys"],
            input=data, stdout=subprocess.PIPE, check=True, timeout=20,
        )
    # Only primary fingerprints belong in the comparison; subkeys have their own fpr records.
    listing = result.stdout.decode("utf-8", errors="replace")
    keys = set(re.findall(r"^pub:.*\nfpr:::::::::([0-9A-F]{40}|[0-9A-F]{64}):", listing, re.M))
    if not keys or len(keys) != len(re.findall(r"^pub:", listing, re.M)):
        raise ValueError("Cannot identify every primary key in the GitHub CLI keyring")
    return keys


def check(keyring: Path, *, prepare: bool) -> str:
    current = keyring.read_bytes()
    checksum = keyring.with_suffix(".sha256")
    old_hash = hashlib.sha256(current).hexdigest()
    if checksum.read_text(encoding="ascii").strip() != f"{old_hash}  {keyring.name}":
        raise ValueError("Bundled GitHub CLI keyring does not match its checksum")
    candidate = fetch(KEY_URL)
    if candidate == current:
        return ""
    if prepare and (output := os.environ.get("GITHUB_OUTPUT")):
        # Even if the guide disagrees, alert maintainers about the changed file.
        with open(output, "a", encoding="utf-8") as handle:
            handle.write("changed=true\n")

    guide = fetch(GUIDE).decode("utf-8")
    new_hash = hashlib.sha256(candidate).hexdigest()
    published = re.findall(rf"`{re.escape(KEY_URL)}` \(Binary\):\s*>\s*```\s*>\s*SHA256: ([0-9a-f]{{64}})\s", guide)
    if published != [new_hash]:
        raise ValueError("GitHub CLI binary keyring SHA-256 disagrees with the Linux guide")
    documented = set(re.findall(r"^> - `([0-9A-F]{40}|[0-9A-F]{64})`\s*$", guide, re.M))
    new = fingerprints(candidate)
    if not documented or new != documented:
        raise ValueError("GitHub CLI keyring fingerprints disagree with the Linux guide")
    old = fingerprints(current)
    if prepare:
        keyring.write_bytes(candidate)
        checksum.write_text(f"{new_hash}  {keyring.name}\n", encoding="ascii")

    return (
        "Review the GitHub CLI APT keyring before merging. Confirm the change against a "
        "[maintainer announcement](https://github.com/cli/cli/issues?q=PGP+rotation).\n\n"
        f"[Keyring]({KEY_URL}) and [Linux guide]({GUIDE}) agree.\n\n"
        f"- Previous SHA-256: `{old_hash}`\n- Proposed SHA-256: `{new_hash}`\n"
        f"- Added: {', '.join(sorted(new - old)) or 'none'}\n"
        f"- Removed: {', '.join(sorted(old - new)) or 'none'}\n"
        f"- Retained: {', '.join(sorted(old & new)) or 'none'}\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="Write the verified candidate to the checkout")
    print(check(KEYRING, prepare=parser.parse_args().prepare), end="")
