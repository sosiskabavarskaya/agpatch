# Changelog

## 2.1.1 — 2026-11-28

- Prevent backup loss when an existing target is inaccessible: only ENOENT means
  missing; access, I/O, and non-directory errors abort cleanup before deletion.
- Recognize interrupted-write staging files, including v2.1.0 names. Preview
  recovery cleanup and remove only with `--delete`, including metadata-write
  crashes; keep rejecting unknown files, unsafe entries, and unindexed originals.
- Continue restore past corrupt or unreadable candidates, accepting only a fully
  validated exact match. Preserve legacy recovery if optional central import fails.
- Validate legacy migration in two passes and import one backup at a time, with
  source-change checks, instead of retaining the whole history in memory.
- Detect running executables by device/inode through parent-directory aliases;
  retain canonical-path checks for still-running replaced executable images.
- Add regression tests for permission/I/O failures, process interruption, old and
  new staging names, corrupt backups, memory limits, and real executable aliases.

## 2.1.0 — 2026-11-28

- Store new backups under `${XDG_DATA_HOME:-~/.local/share}/agpatch/backups`,
  independent of vendor installation/version directories.
- Track separate absolute target paths with private versioned metadata and
  SHA-256 original files. Preserve exact-match restore and zero dependencies.
- Add `migrate` to import validated legacy copies without deleting them; retain
  automatic legacy import during already-patched apply and restore.
- Add preview-first `cleanup`, `--delete`, `--keep N` (default 2 per target),
  `--path`, and `--prune-missing` for removed client-version histories.
- Always retain backups matching installed original/patched binaries. Validate
  complete cleanup plans and serialize writers/deletion with a central lock.
- Ignore access-time updates in concurrency checks to avoid false change alarms.
- Retain Linux/WSL support and Python 3.10+ standard-library-only operation.

## 2.0.0 — 2026-11-28

First packaged stable release of the personal agpatch CLI. Client compatibility
remains experimental; tests use synthetic fixtures only.

- Dependency-free Linux/WSL CLI with status, apply, refresh, and exact-match restore.
- Private content-addressed backups; legacy backups remain readable.
- Reject unsafe targets, lock symlinks, hard links, ownership, permissions, and xattrs.
- Preserve executable permissions on restore; atomic installation and updates.
- Deterministic installation archive and SHA-256 manifest with explicit file allowlist.
- Python 3.10–3.14 CI and tag-triggered GitHub Release workflow.
- English installation, compatibility, rollback, and provenance documentation.
