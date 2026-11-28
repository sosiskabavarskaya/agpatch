# Changelog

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
