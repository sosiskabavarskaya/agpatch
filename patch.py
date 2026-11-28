#!/usr/bin/env python3
"""Local Antigravity Linux/WSL binary maintenance utility."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

VERSION = '2.1.1'
OLD = b'ineligible'
NEW = b'inexigible'
HEX = re.compile(r'[0-9a-f]{64}')
STAGING = re.compile(
    r'(?:\.agpatch-(?:target\.json|[0-9a-f]{64}\.bak)\.tmp-|'
    r'(?:target\.json|[0-9a-f]{64}\.bak)\.)[a-z0-9_]{8}'
)


def path_exists(path):
    """Only ENOENT means absent; permission and I/O errors must propagate."""
    try:
        Path(path).lstat()
    except FileNotFoundError:
        return False
    return True


def checked_stat(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('Expected a regular file with no symlinks or hard links')
    if info.st_uid != os.geteuid():
        raise ValueError('File must belong to the current user')
    if info.st_mode & 0o7022:
        raise ValueError('Refusing special mode bits or group/world-writable file')
    if os.listxattr(path):
        raise ValueError('Extended attributes are unsupported; no change')
    return info


def fingerprint(info):
    # Reads may update atime; it is not evidence of a competing writer.
    return (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
            info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def private_dir(path, create=False):
    if create and not path_exists(path):
        if not path_exists(path.parent):
            private_dir(path.parent, create=True)
        path.mkdir(mode=0o700, exist_ok=True)
        sync_directory(path.parent)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError(f'Backup directory must be owned by you and private (0700): {path}')
    return path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, data, mode, expected=None):
    before = fingerprint(checked_stat(path)) if expected is not None else None
    fd, name = tempfile.mkstemp(prefix='.agpatch-' + path.name + '.tmp-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), stat.S_IMODE(mode) & 0o777)
            os.fsync(stream.fileno())
        if expected is not None:
            if digest(path.read_bytes()) != expected or fingerprint(checked_stat(path)) != before:
                raise ValueError('File changed during operation; retry after update completes')
        os.replace(name, path)
        sync_directory(path.parent)
    finally:
        if path_exists(name):
            os.unlink(name)


def targets(kind, home=None):
    home = home or Path.home()
    if kind in ('agy', 'all'):
        p = home / '.gemini/bin/agy'
        if p.is_file():
            yield p
    if kind in ('desktop', 'all'):
        yield from sorted((home / '.antigravity-server/bin').glob('*/language_server'))


def store_root(create=False):
    base = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
    if not base.is_absolute():
        raise ValueError('XDG_DATA_HOME must be an absolute path')
    app = base / 'agpatch'
    root = app / 'backups'
    if create or path_exists(app):
        private_dir(app, create)
    if create or path_exists(root):
        private_dir(root, create)
    return root


def backup_dir(path):
    key = digest(os.fsencode(os.path.abspath(path)))
    return store_root() / key


def legacy_dir(path):
    return path.parent / ('.' + path.name + '.wslpatch-backups')


def original(data):
    return data.startswith(b'\x7fELF') and OLD in data and NEW not in data


@contextmanager
def file_lock(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'a') as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1 or info.st_mode & 0o7022:
            raise ValueError('Unsafe lock file; no change')
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def read_record(folder):
    private_dir(folder)
    record = folder / 'target.json'
    checked_stat(record)
    metadata = json.loads(record.read_text(encoding='utf-8'))
    if not isinstance(metadata, dict) or metadata.get('schema') != 1:
        raise ValueError(f'Invalid backup metadata: {record}')
    target = metadata.get('path')
    if not isinstance(target, str) or '\x00' in target or not Path(target).is_absolute():
        raise ValueError(f'Invalid backup target: {record}')
    path = Path(os.path.abspath(target))
    if str(path) != target or digest(os.fsencode(target)) != folder.name:
        raise ValueError(f'Backup target hash mismatch: {record}')
    return path


def save_backup(path, data):
    # Called while holding the store lock. Backups never inherit executable bits.
    store_root(create=True)
    folder = private_dir(backup_dir(path), create=True)
    record = folder / 'target.json'
    if path_exists(record):
        if read_record(folder) != path:
            raise ValueError('Backup metadata does not match target')
    else:
        metadata = json.dumps({'schema': 1, 'path': str(path)}, ensure_ascii=True) + '\n'
        atomic_write(record, metadata.encode('utf-8'), 0o600)
    backup = folder / (digest(data) + '.bak')
    if path_exists(backup):
        checked_stat(backup)
        if backup.read_bytes() != data:
            raise ValueError('Existing SHA-256 backup does not match; refusing overwrite')
    else:
        atomic_write(backup, data, 0o600)
    return backup


def legacy_candidates(path):
    folder = legacy_dir(path)
    if path_exists(folder):
        private_dir(folder)
        yield from sorted(folder.glob('*.bak'))
    for suffix in ('.wslpatch.bak', '.bak'):
        p = path.with_name(path.name + suffix)
        if path_exists(p):
            yield p


def candidates(path):
    folder = backup_dir(path)
    if path_exists(folder):
        if read_record(folder) != path:
            raise ValueError('Backup target mismatch')
        yield from sorted(folder.glob('*.bak'))
    yield from legacy_candidates(path)


def read_backup(backup, hashed=True):
    before = fingerprint(checked_stat(backup))
    data = backup.read_bytes()
    if fingerprint(checked_stat(backup)) != before:
        raise ValueError(f'Backup changed while reading: {backup}')
    if not original(data) or (hashed and backup.name != digest(data) + '.bak'):
        raise ValueError(f'Invalid or corrupt original backup: {backup}')
    return data


def matching_backup(path, data):
    for backup in candidates(path):
        try:
            raw = read_backup(backup, backup.parent in (backup_dir(path), legacy_dir(path)))
        except (OSError, ValueError) as exc:
            print(f'Warning: skipping backup {backup}: {exc}', file=sys.stderr)
            continue
        if raw.replace(OLD, NEW) == data:
            return backup, raw
    return None, None


def import_matching_backup(path, source, raw):
    if source.parent == backup_dir(path):
        return source
    try:
        return save_backup(path, raw)
    except (OSError, ValueError) as exc:
        # A failed optional import must not prevent exact-match legacy recovery.
        print(f'Warning: central import failed; retaining legacy copy {source}: {exc}',
              file=sys.stderr)
        return source


def running(path):
    target = path.stat()
    identity = (target.st_dev, target.st_ino)
    canonical = str(path.resolve(strict=True))
    for entry in Path('/proc').glob('[0-9]*/exe'):
        try:
            executable = entry.stat()
            if (executable.st_dev, executable.st_ino) == identity:
                return True
            # Also detect a still-running replaced inode at the same canonical path.
            if os.readlink(entry).removesuffix(' (deleted)') == canonical:
                return True
        except OSError:
            continue
    return False


def handle(path, action):
    path = Path(os.path.abspath(path))
    checked_stat(path)
    if action == 'status':
        return operate(path, action)
    if os.geteuid() == 0:
        raise ValueError('Do not run as root; use your normal Linux/WSL account')
    with file_lock(store_root(create=True) / '.lock'):
        with file_lock(path.with_name('.' + path.name + '.wslpatch.lock')):
            checked_stat(path)
            return operate(path, action)


def operate(path, action):
    if action == 'migrate':
        # First validate everything, retaining only small records, not file bytes.
        copies = []
        for source in legacy_candidates(path):
            raw = read_backup(source, source.parent == legacy_dir(path))
            copies.append((source, digest(raw), fingerprint(checked_stat(source))))
            del raw
        # Revalidate each source during import; interrupted imports are repeatable.
        for source, sha, snapshot in copies:
            raw = read_backup(source, source.parent == legacy_dir(path))
            if digest(raw) != sha or fingerprint(checked_stat(source)) != snapshot:
                raise ValueError(f'Legacy backup changed during migration: {source}')
            save_backup(path, raw)
            del raw
        print(f'{path}: imported {len(copies)} legacy backup(s); originals retained.')
        return
    data = path.read_bytes()
    if not data.startswith(b'\x7fELF'):
        raise ValueError('Not an ELF binary')
    sha = digest(data)
    old_count, new_count = data.count(OLD), data.count(NEW)
    state = ('original' if old_count and not new_count else
             'patched' if new_count and not old_count else 'unknown/mixed')
    print(f'{path}\n  state={state} original={old_count} modified={new_count}\n  sha256={sha}')
    if action == 'status':
        print(f'  backup_store={store_root()}\n  backups={len(list(candidates(path)))}')
        return
    if state == 'unknown/mixed':
        raise ValueError('Unknown or mixed signature state; no change')
    if action == 'apply' and state == 'patched':
        backup, raw = matching_backup(path, data)
        if backup:
            backup = import_matching_backup(path, backup, raw)
        print('  Already appears patched; no change.' +
              (f' Matching backup: {backup}' if backup else ' No matching backup found.'))
        return
    if action == 'restore' and state == 'original':
        print('  Already original; no change.')
        return
    if running(path):
        raise ValueError('Backend is running; close its client and stop the process first')
    if action == 'apply':
        mode = path.stat().st_mode
        backup = save_backup(path, data)
        patched = data.replace(OLD, NEW)
        atomic_write(path, patched, mode, expected=sha)
        print(f'  Patched {old_count} occurrences; backup: {backup}')
        print(f'  patched_sha256={digest(patched)}')
    elif action == 'restore':
        backup, raw = matching_backup(path, data)
        if backup is None:
            raise ValueError('No matching original backup; no change')
        backup = import_matching_backup(path, backup, raw)
        atomic_write(path, raw, path.stat().st_mode, expected=sha)
        print(f'  Restored from {backup}; backup retained.')


def target_snapshot(path):
    try:
        before = fingerprint(checked_stat(path))
    except FileNotFoundError:
        return None, None
    data = path.read_bytes()
    if fingerprint(checked_stat(path)) != before:
        raise ValueError(f'Target changed during cleanup planning: {path}')
    if not original(data) and not (data.startswith(b'\x7fELF') and NEW in data and OLD not in data):
        raise ValueError(f'Unknown/mixed target; cleanup refused: {path}')
    return (before, digest(data)), data


def cleanup(keep=2, delete=False, path=None, prune_missing=False):
    if keep < 0:
        raise ValueError('--keep must be nonnegative')
    if delete and os.geteuid() == 0:
        raise ValueError('Do not run as root')
    root = store_root()
    if not path_exists(root):
        print('No central backups found.')
        return
    selected = Path(os.path.abspath(path)) if path is not None else None
    with file_lock(root / '.lock'):
        folders = [backup_dir(selected)] if selected else sorted(p for p in root.iterdir() if p.name != '.lock')
        plan, snapshots = [], []
        for folder in folders:
            if selected and not path_exists(folder):
                continue
            if HEX.fullmatch(folder.name) is None:
                raise ValueError(f'Unexpected backup store entry: {folder}')
            private_dir(folder)
            entries = sorted(folder.iterdir())
            staging = [p for p in entries if STAGING.fullmatch(p.name)]
            for temporary in staging:
                plan.append((temporary, checked_stat(temporary), True, 'interrupted write'))
            if not path_exists(folder / 'target.json'):
                if any(p not in staging for p in entries):
                    raise ValueError(f'Missing target metadata in nonempty history: {folder}')
                # A crash may occur before the first metadata rename. Only recognized
                # staging files (or an empty directory) are safe without metadata.
                continue
            target = read_record(folder)
            snapshot, current = target_snapshot(target)
            snapshots.append((target, snapshot))
            versions = []
            for backup in entries:
                if backup.name == 'target.json' or backup in staging:
                    continue
                info = checked_stat(backup)
                raw = read_backup(backup)
                active = current is not None and (raw == current or raw.replace(OLD, NEW) == current)
                versions.append((backup, info, active))
            versions.sort(key=lambda v: (-v[1].st_mtime_ns, v[0].name))
            for index, (backup, info, active) in enumerate(versions):
                missing = snapshot is None and prune_missing
                remove = missing or (index >= keep and not active)
                reason = ('missing target' if missing else 'installed version' if active
                          else 'retention' if not remove else 'obsolete')
                plan.append((backup, info, remove, reason))
        total = sum(info.st_size for _, info, remove, _ in plan if remove)
        for backup, info, remove, reason in plan:
            print(f'{"DELETE" if remove else "KEEP"} {backup} ({info.st_size} bytes; {reason})')
        count = sum(remove for _, _, remove, _ in plan)
        print(f'{"Plan:" if delete else "Dry run:"} {count} file(s), {total} bytes; keep={keep}.')
        if not delete:
            print('No files removed. Use --delete to execute this plan.')
            return
        # Recheck the complete plan before the first unlink; no recursive deletion.
        for target, snapshot in snapshots:
            if target_snapshot(target)[0] != snapshot:
                raise ValueError(f'Target changed; cleanup cancelled: {target}')
        for backup, info, _, _ in plan:
            if fingerprint(checked_stat(backup)) != fingerprint(info):
                raise ValueError(f'Backup changed; cleanup cancelled: {backup}')
        for backup, _, remove, _ in plan:
            if remove:
                backup.unlink()
                sync_directory(backup.parent)
        print(f'Removed {count} file(s); target files and legacy backups unchanged.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version=VERSION)
    parser.add_argument('action', choices=['status', 'apply', 'restore', 'refresh', 'migrate', 'cleanup'])
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--target', choices=['agy', 'desktop', 'all'])
    group.add_argument('--path', type=Path, help='Explicit binary path (also selects its backup history)')
    parser.add_argument('--keep', type=int, help='Cleanup: retain N newest backups per target (default: 2)')
    parser.add_argument('--delete', action='store_true', help='Cleanup: execute deletion; otherwise preview only')
    parser.add_argument('--prune-missing', action='store_true',
                        help='Cleanup: discard all backups for missing target paths')
    args = parser.parse_args()
    if args.action == 'cleanup':
        if args.target is not None:
            parser.error('cleanup accepts --path or the entire store, not --target')
        if args.keep is not None and args.keep < 0:
            parser.error('--keep must be nonnegative')
        try:
            cleanup(2 if args.keep is None else args.keep, args.delete, args.path, args.prune_missing)
        except (OSError, ValueError) as exc:
            print(f'cleanup: {exc}', file=sys.stderr)
            return 1
        return 0
    if args.keep is not None or args.delete or args.prune_missing:
        parser.error('--keep, --delete and --prune-missing are only supported for cleanup')
    paths = [args.path] if args.path else list(targets(args.target or 'all'))
    if not paths:
        parser.error('No target binaries found')
    failed = False
    for path in dict.fromkeys(Path(os.path.abspath(p)) for p in paths):
        try:
            handle(path, 'apply' if args.action == 'refresh' else args.action)
        except (OSError, ValueError) as exc:
            print(f'{path}: {exc}', file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
