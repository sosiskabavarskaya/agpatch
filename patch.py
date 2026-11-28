#!/usr/bin/env python3
"""Local Antigravity WSL binary maintenance utility."""
import argparse
import fcntl
import hashlib
import os
import stat
import sys
import tempfile
from pathlib import Path

VERSION = '2.0.0'
OLD = b'ineligible'
NEW = b'inexigible'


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


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic_write(path, data, mode, expected=None):
    before = checked_stat(path) if expected is not None else None
    fd, name = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), stat.S_IMODE(mode) & 0o777)
            os.fsync(stream.fileno())
        if expected is not None:
            if digest(path.read_bytes()) != expected or checked_stat(path) != before:
                raise ValueError('File changed during operation; retry after update completes')
        os.replace(name, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def targets(kind, home=None):
    home = home or Path.home()
    if kind in ('agy', 'all'):
        p = home / '.gemini/bin/agy'
        if p.is_file():
            yield p
    if kind in ('desktop', 'all'):
        yield from sorted((home / '.antigravity-server/bin').glob('*/language_server'))


def backup_dir(path):
    return path.parent / ('.' + path.name + '.wslpatch-backups')


def original(data):
    return data.startswith(b'\x7fELF') and OLD in data and NEW not in data


def save_backup(path, data, mode):
    folder = backup_dir(path)
    folder.mkdir(mode=0o700, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError('Backup directory must be owned by you and private (0700)')
    backup = folder / (digest(data) + '.bak')
    if backup.exists():
        checked_stat(backup)
        if backup.read_bytes() != data:
            raise ValueError('Existing SHA-256 backup does not match; refusing overwrite')
    else:
        atomic_write(backup, data, 0o600)
    return backup


def candidates(path):
    yield from sorted(backup_dir(path).glob('*.bak'))
    for suffix in ('.wslpatch.bak', '.bak'):
        p = path.with_name(path.name + suffix)
        if p.is_file():
            yield p


def matching_backup(path, data):
    for backup in candidates(path):
        checked_stat(backup)
        raw = backup.read_bytes()
        if original(raw) and raw.replace(OLD, NEW) == data:
            if backup.parent == backup_dir(path) and backup.stem != digest(raw):
                continue
            return backup, raw
    return None, None


def running(path):
    # Detect processes whose executable is this file (including replaced inode).
    for entry in Path('/proc').glob('[0-9]*/exe'):
        try:
            name = os.readlink(entry).removesuffix(' (deleted)')
            if name == str(path):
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
        raise ValueError('Do not run as root; use your normal WSL account')
    lock_path = path.with_name('.' + path.name + '.wslpatch.lock')
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'a') as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1 or info.st_mode & 0o022:
            raise ValueError('Unsafe lock file; no change')
        fcntl.flock(lock, fcntl.LOCK_EX)
        checked_stat(path)
        return operate(path, action)


def operate(path, action):
    data = path.read_bytes()
    if not data.startswith(b'\x7fELF'):
        raise ValueError('Not an ELF binary')
    sha = digest(data)
    old_count, new_count = data.count(OLD), data.count(NEW)
    state = ('original' if old_count and not new_count else
             'patched' if new_count and not old_count else 'unknown/mixed')
    print(f'{path}\n  state={state} original={old_count} modified={new_count}\n  sha256={sha}')
    if action == 'status':
        print(f'  backups={len(list(candidates(path)))}')
        return
    if state == 'unknown/mixed':
        raise ValueError('Unknown or mixed signature state; no change')
    if action == 'apply' and state == 'patched':
        backup, _ = matching_backup(path, data)
        print('  Already appears patched; no change.' + (' Matching backup found.' if backup else ' No matching backup found.'))
        return
    if action == 'restore' and state == 'original':
        print('  Already original; no change.')
        return
    if running(path):
        raise ValueError('Backend is running; close its client and stop the process first')
    if action == 'apply':
        mode = path.stat().st_mode
        backup = save_backup(path, data, mode)
        patched = data.replace(OLD, NEW)
        assert len(patched) == len(data)
        atomic_write(path, patched, mode, expected=sha)
        print(f'  Patched {old_count} occurrences; backup: {backup}')
        print(f'  patched_sha256={digest(patched)}')
    elif action == 'restore':
        backup, raw = matching_backup(path, data)
        if backup is None:
            raise ValueError('No matching original backup; no change')
        atomic_write(path, raw, path.stat().st_mode, expected=sha)
        print(f'  Restored from {backup}; backup retained.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version=VERSION)
    parser.add_argument('action', choices=['status', 'apply', 'restore', 'refresh'])
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--target', choices=['agy', 'desktop', 'all'], default='all')
    group.add_argument('--path', type=Path, help='Explicit binary path')
    args = parser.parse_args()
    paths = [args.path] if args.path else list(targets(args.target))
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
