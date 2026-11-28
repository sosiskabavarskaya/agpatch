# agpatch

A small, dependency-free CLI for maintaining a local Antigravity client patch on
Linux and WSL. Python 3.10 or newer; no pip packages, daemon, network access, or
administrator privileges are required by the CLI.

This is a **private personal project**. Version 2.1.1 hardens backup cleanup and
recovery, handles interrupted writes, and reduces migration memory use. A stable
CLI release does not imply verified compatibility with current Google clients.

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
mkdir -p ~/Downloads/agpatch-2.1.1
cd ~/Downloads/agpatch-2.1.1
gh release download v2.1.1 --repo sosiskabavarskaya/agpatch \
  --pattern 'agpatch-2.1.1-linux.tar.gz' --pattern SHA256SUMS
sha256sum -c SHA256SUMS
tar -xzf agpatch-2.1.1-linux.tar.gz
cd agpatch-2.1.1-linux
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
git checkout v2.1.1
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
agpatch migrate                  # copy legacy backups into the central store
agpatch cleanup                  # preview obsolete backup removal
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
apply/restore refuse it. Cleanup also refuses an unknown installed target. Applying again is a no-op. A previously patched file
without a matching backup cannot be restored by agpatch.

Exit codes: `0` means the requested operation completed (including no-ops),
`1` means at least one target failed, and `2` means invalid arguments or no
matching targets. Cleanup works even with no clients installed. Multi-target operations are not transactional: some files may
succeed while another fails. Inspect the output before retrying.

## Upgrade and client updates

To upgrade the CLI, download the desired release into a fresh directory, verify
`SHA256SUMS`, extract, and run `bash install.sh` again. No configuration migration
is needed. Run `agpatch migrate` to copy v2.0 backups into the central store;
legacy copies remain readable. Keep `XDG_DATA_HOME` consistent across commands.
Installing an older release rolls back the CLI, but v2.0 cannot read central copies.

Google updates can replace patched files. Let the update finish, close the client
again, run `agpatch status`, then `agpatch refresh`. Each new original gets a
separate central backup. No copies are automatically deleted, and no automatic
reapplication or client process termination occurs.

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

## Central backups and migration

New originals are stored outside the client installation:

```text
${XDG_DATA_HOME:-$HOME/.local/share}/agpatch/backups/
  <sha256-of-absolute-target-path>/
    target.json
    <sha256-of-original-bytes>.bak
```

`XDG_DATA_HOME` must be absolute when set; an empty value uses the default.
Directories are private (`0700`), and backups/metadata use `0600`. Metadata records
schema version 1 and the absolute local target path. Treat the entire store as
private: it contains Google executables and local paths. Never upload it to GitHub.
A vendor updater deleting an old installation directory no longer removes these
central copies. Each backup may consume hundreds of MB.

Histories are separate for each absolute target path, including desktop version
paths; different binaries with the same name never share a history. Renaming a
client directory or changing `XDG_DATA_HOME` does not automatically relocate its
history. Keep an external private copy of the store if you need disaster recovery.

v2.0 directories (`.<binary>.wslpatch-backups/<sha256>.bak`) and sibling `.bak` /
`.wslpatch.bak` files remain rollback candidates. `agpatch migrate` validates and
copies all legacy originals for selected/discovered targets into the central
store, without changing the client or deleting old copies. It is safe to repeat.
Use `--path` for an existing target outside automatic discovery. Applying to an
already patched file or restoring it also imports the matching legacy original.
Migration validates all sources first, then revalidates and imports them one at
a time. Memory use depends on a single backup rather than the entire history.
If a source changes or an import fails, earlier imports may remain; legacy files
are retained and migration can be repeated. No vendor binaries are downloaded or
executed during migration.

Restore skips unreadable, unsafe, or corrupt backup candidates with a warning
and continues looking for an exact, validated match. It never restores an
unverified candidate. A corrupt central copy does not block recovery from a
verified legacy original: if optional central import fails, restore warns and
uses the retained legacy copy. Invalid directory metadata remains an error.

Restore retains backups and the target's current executable permissions. If you
roll back the CLI to v2.0, it will not see central backups: restore with v2.1 first
or retain the original legacy copies. Uninstall leaves the central store intact.

## Clean up obsolete backup versions

```bash
agpatch cleanup                             # preview; retain 2 newest per path
agpatch cleanup --delete                    # execute the default retention plan
agpatch cleanup --keep 1                    # preview a different retention count
agpatch cleanup --prune-missing             # also preview all copies for missing paths
agpatch cleanup --prune-missing --delete    # reclaim removed client-version histories
agpatch cleanup --path /old/client/backend --keep 0  # inspect just one history
```

Cleanup manages **central backup files and recognized interrupted-write files
only**. It never removes client binaries, Google installation/version
directories, or legacy backups. It works without
installed clients. `--path` selects one absolute target path even if it is gone;
otherwise all central histories are inspected. `--target` is not supported here.

The newest `--keep N` copies (default 2, ordered by backup modification time with
SHA-256 as a deterministic tie-breaker) are retained for each path. Reusing an
existing copy does not make it newer. In addition, any original exactly matching
the installed original or producing the installed patched bytes is always kept,
even with `--keep 0`. Retention can therefore keep more than N files. Copies for
missing paths still follow retention unless `--prune-missing` is supplied; that
option discards all their copies regardless of N. Only a missing-file error
counts as absence: access errors, I/O errors, or a non-directory path component
cancel cleanup before deletion. A temporarily missing or moved client counts as
missing, so review the preview carefully.

Interrupted writes use `.agpatch-<destination>.tmp-<8-character-suffix>` names.
Cleanup also recognizes v2.1.0 staging names (`<destination>.<8-character-suffix>`).
Within the central store, destinations must be `target.json` or `<sha256>.bak`.
These files appear as `interrupted write` in the preview and are removed only
with `--delete`, under the store lock. A history without metadata is processed
only if it contains exclusively recognized staging files or is empty; real
backups without metadata and unknown files cause an error. Staging files beside
client binaries are outside the central cleanup scope.

`cleanup` prints KEEP/DELETE decisions, reasons, candidate file count, and bytes to
reclaim (including recognized staging files). Nothing is removed without
`--delete`. Plans are recalculated on each invocation. A shared store lock serializes cleanup with apply/restore/migrate;
metadata, hashes, ownership, file types, and installed target snapshots are
validated before any deletion. Corruption, unsafe entries, or an unknown/mixed
installed target abort the whole plan. Keep clients/updaters stopped: external
programs do not honor agpatch locks. I/O errors during deletion can still leave a
partially completed plan; rerun after resolving the error. Empty history directories
and metadata remain for subsequent reuse. Deleting a backup is irreversible.

## Safety boundaries

Writers use a shared store lock and a per-target lock, same-directory atomic replacement, file and
directory fsync, and a pre-replacement hash/metadata check. Unsafe file types,
ownership, permissions, and extended attributes are rejected. Existing
content-addressed backups must match their name and bytes.

The lock coordinates agpatch only. A vendor updater or another process can still
race the final check/rename. `/proc` process detection compares executable device
and inode, so parent-directory aliases do not bypass it, and also checks canonical
paths for still-running replaced executables. Detection is best effort and may
be limited by permissions or namespaces. Keep the client/updater stopped. Use only
trusted, user-controlled directories; this is not a defense against another
process running as your user. The entire target and backups are read into memory,
so large files need sufficient RAM and disk space. Atomic writes preserve regular
permission bits, not timestamps or arbitrary metadata.

## Development and releases

Everything, including tests and packaging, uses the Python standard library.
Tests use synthetic ELF-like bytes plus temporary copies of a local OS executable
for process-detection checks; they do not test vendor functionality.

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
