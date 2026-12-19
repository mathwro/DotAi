#!/bin/sh
# Ubuntu and Ubuntu-based WSL, for both first installs and upgrades.
set -eu
cd "$(dirname "$0")"
sha256sum -c githubcli-archive-keyring.sha256

sudo_cmd=
if [ "$(id -u)" -ne 0 ]; then sudo_cmd=sudo; fi
key=githubcli-archive-keyring.gpg
target="/etc/apt/keyrings/$key"
source="/etc/apt/sources.list.d/github-cli.list"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
arch=$(dpkg --print-architecture)
printf 'deb [arch=%s signed-by=%s] https://cli.github.com/packages stable main\n' "$arch" "$target" > "$tmp/github-cli.list"

$sudo_cmd install -d -m 755 "/etc/apt/keyrings" "/etc/apt/sources.list.d"
if ! cmp -s "$key" "$target"; then
    $sudo_cmd install -m 644 "$key" "$target"
fi
$sudo_cmd install -m 644 "$tmp/github-cli.list" "$source"
$sudo_cmd apt-get update
$sudo_cmd apt-get install -y gh
