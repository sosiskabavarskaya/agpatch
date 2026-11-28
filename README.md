# agpatch

A small, dependency-free CLI for maintaining a local Antigravity client patch on
Linux and WSL. Python 3.10 or newer; no pip packages, daemon, network access, or
administrator privileges are required by the CLI.

This is a **private personal project**. Version 2.0.0 is the first packaged
release. A stable CLI release does not imply verified compatibility with current
Google clients.

## What it does

agpatch replaces every byte occurrence of `ineligible` with the equal-length
`inexigible` in a supported local ELF file. It saves the original before changing
anything and restores only an original whose patched bytes exactly match the
current file. File size and offsets stay unchanged. This is a broad string
substitution, not a version-aware binary analysis; a matching string alone does
not prove compatibility or correct behavior.

The patch technique is credited to
[confeden/Antigravity](https://github.com/confeden/Antigravity), by Justin
(GitHub: confeden). agpatch is a separate Python implementation, maintained by
[sosiskabavarskaya](https://github.com/sosiskabavarskaya). See
[NOTICE.md](NOTICE.md) and [LICENSE](LICENSE) for provenance and restrictions.
No upstream source, Google executable, backup, account data, or credential is
included in the release.

## Requirements and compatibility

- Linux, including Ubuntu 22.04+ under WSL2, with Python 3.10+ and Bash.
- A user-owned ELF backend on a Linux filesystem. Use the WSL Linux home
  directory; Windows filesystems, Windows PE files, macOS, system installations
  requiring root, symlinks, hard links, special permission bits, extended
  attributes/ACLs, and group/world-writable binaries are unsupported.
- The historical input README reported AGY 1.5.18 with VS Code extension 1.13.0
  under WSL. That report has not been independently verified. Current AGY and
  desktop backends have **not** been validated against real vendor binaries.
- Native Linux is supported by the file operations; automatic discovery covers
  only the two layouts below. Other layouts require `--path`.
- Architecture independent Python code; the local executable must already run
  on your machine. No Google binaries are downloaded or executed by agpatch.

This tool cannot grant server-side access, change account eligibility or region,
or fix network restrictions. It does not implement the proxy, DNS, or services
provided by the upstream project. Client modification can break startup, updates,
code signing/integrity checks, or account access and may violate service terms.
Use only on software and accounts you are authorized to modify. Read Google's
applicable terms before use. Keep important work backed up.

## Install on Ubuntu / WSL

Run these commands **inside Ubuntu**, as your regular user, without `sudo`.
The repository and its releases are private, so authenticate GitHub CLI first
(`gh auth login`). GitHub CLI is needed for fetching private releases, not for
running agpatch. If Python is missing, install Ubuntu's `python3` package first.

```bash
mkdir -p ~/Downloads/agpatch-2.0.0
cd ~/Downloads/agpatch-2.0.0
gh release download v2.0.0 --repo sosiskabavarskaya/agpatch \
  --pattern 'agpatch-2.0.0-linux.tar.gz' --pattern SHA256SUMS
sha256sum -c SHA256SUMS
tar -xzf agpatch-2.0.0-linux.tar.gz
cd agpatch-2.0.0-linux
bash install.sh
export PATH="$HOME/.local/bin:$PATH"
agpatch --version
```

The installer atomically installs `~/.local/bin/agpatch`. It checks Python and
refuses a symlink destination. If `~/.local/bin` is absent from your shell's PATH,
add `export PATH="$HOME/.local/bin:$PATH"` to `~/.bashrc` (or your shell's startup
file), then open a new terminal. Checksums detect corruption; they are not an
independent signature of publisher identity.

Alternatively, install from a reviewed checkout:

```bash
gh repo clone sosiskabavarskaya/agpatch
cd agpatch
git checkout v2.0.0
bash install.sh
```

## Usage

First inspect, then close the client and stop its backends before modifying a
file. Restart the client after applying or restoring.

```bash
agpatch status
agpatch apply --target agy
agpatch apply --target desktop
agpatch refresh                  # alias for apply; no download or watcher
agpatch restore --target all
agpatch status --path /absolute/path/to/backend
agpatch apply --path /absolute/path/to/backend
agpatch --help
```

Automatic discovery checks `~/.gemini/bin/agy` and every
`~/.antigravity-server/bin/*/language_server`. The default target is `all`.
Missing targets are skipped; finding no targets is an error. Discovery never
changes the Windows application. With `--path`, only that file is selected.

`status` reports signature counts, SHA-256, and backup candidate count. Its
`original`/`patched` labels describe byte signatures, not vendor authenticity.
An ELF containing neither signature or both is reported as `unknown/mixed`;
apply/restore refuse it. Applying again is a no-op. A previously patched file
without a matching backup cannot be restored by agpatch.

Exit codes: `0` means the requested operation completed (including no-ops),
`1` means at least one target failed, and `2` means invalid arguments or no
matching targets. Multi-target operations are not transactional: some files may
succeed while another fails. Inspect the output before retrying.

## Upgrade and client updates

To upgrade the CLI, download the desired release into a fresh directory, verify
`SHA256SUMS`, extract, and run `bash install.sh` again. No configuration migration
is needed. Installing an older release similarly rolls back the CLI itself.

Google updates can replace patched files. Let the update finish, close the client
again, run `agpatch status`, then `agpatch refresh`. Each new original gets a
separate backup. No automatic reapplication or client process termination occurs.

## Restore and uninstall

```bash
agpatch restore
bash uninstall.sh   # from the extracted release or checkout
```

To remove only the CLI without a checkout: `rm -- "$HOME/.local/bin/agpatch"`.
Uninstall never restores or deletes Google files or backups. Restore first if you
want to undo the binary patch. If no matching backup survives, reinstall that
client from Google's official distribution; do not copy an unrelated old backend
into place.

Backups live beside each binary in
`.<binary>.wslpatch-backups/<original-sha256>.bak`, with private directories and
new backup files set to `0600`. Existing legacy `.bak` and `.wslpatch.bak` files
are accepted only if their bytes produce the exact current patched file.
Restoration retains backups and the target's current executable permissions.
A vendor updater may remove old version directories and their backups. Each
backup can consume hundreds of MB; keep your own private external copy if needed.
Never upload these vendor files, backups, or local diagnostic paths to GitHub.

## Safety boundaries

Writers use a per-target lock, same-directory atomic replacement, file and
directory fsync, and a pre-replacement hash/metadata check. Unsafe file types,
ownership, permissions, and extended attributes are rejected. Existing
content-addressed backups must match their name and bytes.

The lock coordinates agpatch only. A vendor updater or another process can still
race the final check/rename. `/proc` process detection is best effort and may be
limited by permissions or namespaces. Keep the client/updater stopped. Use only
trusted, user-controlled directories; this is not a defense against another
process running as your user. The entire target and backups are read into memory,
so large files need sufficient RAM and disk space. Atomic writes preserve regular
permission bits, not timestamps or arbitrary metadata.

## Development and releases

Everything, including tests and packaging, uses the Python standard library.
Tests use synthetic ELF-like bytes and do not test vendor functionality.

```bash
python3 -m unittest -v
bash -n install.sh uninstall.sh
python3 scripts/build_release.py
(cd dist && sha256sum -c SHA256SUMS)
```

CI runs tests on Python 3.10 through 3.14 on Ubuntu. Tag `v<VERSION>` after
updating `patch.py` and `CHANGELOG.md` to build and publish a GitHub Release.
The release workflow checks the tag/version match and runs the tests. Keep this
repository private. GitHub Actions availability depends on the account's private
repository quota.

The deterministic `agpatch-<version>-linux.tar.gz` is an installation bundle for
all Linux architectures with Python 3.10+. It contains only seven allowlisted
project files; `SHA256SUMS` accompanies it. GitHub's automatic source archives
also include project tests and workflows. No compiled vendor components are used.
