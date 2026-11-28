"""Central backup store and retention tests; all data is synthetic and isolated."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import patch as cli


class StoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        environment = patch.dict(os.environ, {'XDG_DATA_HOME': str(self.home / 'data')})
        environment.start()
        self.addCleanup(environment.stop)
        self.path = self.home / 'client' / 'backend'
        self.path.parent.mkdir()
        self.raw = b'\x7fELF-synthetic-' + cli.OLD
        self.write_target(self.raw)

    def write_target(self, raw):
        self.path.write_bytes(raw)
        self.path.chmod(0o755)

    def add_versions(self, count=4):
        versions = []
        for index in range(count):
            raw = self.raw + str(index).encode()
            self.write_target(raw)
            cli.handle(self.path, 'apply')
            backup = cli.backup_dir(self.path) / (cli.digest(raw) + '.bak')
            os.utime(backup, ns=(1000000000 + index, 1000000000 + index))
            versions.append(backup)
        return versions

    def cleanup(self, **kwargs):
        output = io.StringIO()
        with redirect_stdout(output):
            cli.cleanup(**kwargs)
        return output.getvalue()

    def test_xdg_layout_and_private_metadata(self):
        cli.handle(self.path, 'apply')
        root = self.home / 'data/agpatch/backups'
        self.assertEqual(cli.store_root(), root)
        folder = cli.backup_dir(self.path)
        self.assertEqual(folder.parent, root)
        self.assertEqual(folder.name, cli.digest(os.fsencode(str(self.path))))
        for directory in (root.parent, root, folder):
            self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        record = folder / 'target.json'
        self.assertEqual(record.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(record.read_text()), {'schema': 1, 'path': str(self.path)})
        self.assertFalse(cli.legacy_dir(self.path).exists())

    def test_default_xdg_path_and_empty_status_no_writes(self):
        with patch.dict(os.environ, {'HOME': str(self.home), 'XDG_DATA_HOME': ''}):
            root = self.home / '.local/share/agpatch/backups'
            self.assertEqual(cli.store_root(), root)
            cli.handle(self.path, 'status')
            self.cleanup(delete=True)
            self.assertFalse(root.parent.exists())

    def test_relative_xdg_rejected(self):
        with patch.dict(os.environ, {'XDG_DATA_HOME': 'relative'}):
            with self.assertRaises(ValueError):
                cli.handle(self.path, 'apply')
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_same_basename_different_targets_isolated(self):
        cli.handle(self.path, 'apply')
        other = self.home / 'other/backend'
        other.parent.mkdir()
        other.write_bytes(self.raw)
        other.chmod(0o755)
        cli.handle(other, 'apply')
        self.assertNotEqual(cli.backup_dir(self.path), cli.backup_dir(other))
        self.assertTrue(any(cli.backup_dir(other).glob('*.bak')))

    def test_store_survives_removed_target_directory(self):
        cli.handle(self.path, 'apply')
        self.path.unlink()
        self.path.with_name('.backend.wslpatch.lock').unlink()
        self.path.parent.rmdir()
        self.write_directory_again()
        self.write_target(self.raw.replace(cli.OLD, cli.NEW))
        cli.handle(self.path, 'restore')
        self.assertEqual(self.path.read_bytes(), self.raw)

    def write_directory_again(self):
        self.path.parent.mkdir()

    def test_migrate_all_legacy_versions_and_idempotence(self):
        folder = cli.legacy_dir(self.path)
        folder.mkdir(mode=0o700)
        older = self.raw + b'older'
        (folder / (cli.digest(older) + '.bak')).write_bytes(older)
        legacy = self.path.with_name(self.path.name + '.bak')
        legacy.write_bytes(self.raw)
        for _ in range(2):
            cli.handle(self.path, 'migrate')
        self.assertEqual(len(list(cli.backup_dir(self.path).glob('*.bak'))), 2)
        self.assertTrue(legacy.exists())
        self.assertTrue(folder.exists())
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_already_patched_imports_legacy(self):
        legacy = self.path.with_name(self.path.name + '.bak')
        legacy.write_bytes(self.raw)
        self.write_target(self.raw.replace(cli.OLD, cli.NEW))
        cli.handle(self.path, 'apply')
        self.assertTrue((cli.backup_dir(self.path) / (cli.digest(self.raw) + '.bak')).exists())
        self.assertTrue(legacy.exists())

    def test_migrate_rejects_corruption_before_import(self):
        folder = cli.legacy_dir(self.path)
        folder.mkdir(mode=0o700)
        (folder / ('0' * 64 + '.bak')).write_bytes(self.raw)
        with self.assertRaises(ValueError):
            cli.handle(self.path, 'migrate')
        self.assertFalse(cli.backup_dir(self.path).exists())

    def test_cleanup_preview_then_keep_two(self):
        versions = self.add_versions()
        before = {p: p.read_bytes() for p in versions}
        output = self.cleanup()
        self.assertIn('Dry run: 2 backup(s)', output)
        self.assertEqual({p: p.read_bytes() for p in versions}, before)
        self.cleanup(delete=True)
        self.assertEqual([p.exists() for p in versions], [False, False, True, True])
        cli.handle(self.path, 'restore')
        self.assertEqual(self.path.read_bytes(), self.raw + b'3')

    def test_keep_zero_protects_installed_old_version(self):
        versions = self.add_versions()
        self.write_target((self.raw + b'0').replace(cli.OLD, cli.NEW))
        self.cleanup(keep=0, delete=True)
        self.assertEqual([p.exists() for p in versions], [True, False, False, False])
        cli.handle(self.path, 'restore')
        self.assertEqual(self.path.read_bytes(), self.raw + b'0')

    def test_active_version_is_additional_to_retention(self):
        versions = self.add_versions()
        self.write_target((self.raw + b'0').replace(cli.OLD, cli.NEW))
        self.cleanup(keep=2, delete=True)
        self.assertEqual([p.exists() for p in versions], [True, False, True, True])

    def test_original_target_also_protected(self):
        versions = self.add_versions()
        self.write_target(self.raw + b'0')
        self.cleanup(keep=0, delete=True)
        self.assertEqual([p.exists() for p in versions], [True, False, False, False])

    def test_missing_target_retention_then_remove_all(self):
        versions = self.add_versions()
        self.path.unlink()
        self.cleanup(keep=1, delete=True, path=self.path)
        self.assertEqual([p.exists() for p in versions], [False, False, False, True])
        self.cleanup(keep=0, delete=True, path=self.path)
        self.assertFalse(list(cli.backup_dir(self.path).glob('*.bak')))
        self.cleanup(keep=0, delete=True)

    def test_path_filter_and_legacy_not_removed(self):
        versions = self.add_versions()
        other = self.home / 'other'
        other.write_bytes(self.raw)
        other.chmod(0o755)
        cli.handle(other, 'apply')
        legacy = self.path.with_name(self.path.name + '.bak')
        legacy.write_bytes(self.raw)
        self.cleanup(keep=0, delete=True, path=other)
        self.assertTrue(all(p.exists() for p in versions))
        self.assertTrue(legacy.exists())

    def test_corrupt_backup_aborts_entire_cleanup(self):
        versions = self.add_versions()
        versions[0].write_bytes(b'bad')
        with self.assertRaises(ValueError):
            self.cleanup(keep=0, delete=True)
        self.assertTrue(all(p.exists() for p in versions))

    def test_metadata_tampering_rejected(self):
        versions = self.add_versions()
        record = cli.backup_dir(self.path) / 'target.json'
        record.write_text(json.dumps({'schema': 1, 'path': str(self.home / 'wrong')}))
        with self.assertRaises(ValueError):
            self.cleanup(keep=0, delete=True)
        self.assertTrue(all(p.exists() for p in versions))

    def test_symlink_backup_never_deleted(self):
        versions = self.add_versions()
        versions[0].unlink()
        versions[0].symlink_to(self.path)
        with self.assertRaises(ValueError):
            self.cleanup(keep=0, delete=True)
        self.assertTrue(versions[0].is_symlink())
        self.assertTrue(self.path.exists())

    def test_unsafe_store_refused(self):
        cli.store_root(create=True).chmod(0o755)
        with self.assertRaises(ValueError):
            cli.handle(self.path, 'apply')
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_store_symlink_refused(self):
        root = cli.store_root(create=True)
        root.rmdir()
        root.symlink_to(self.path.parent, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.cleanup(delete=True)
        self.assertTrue(self.path.exists())

    def test_unknown_target_refuses_cleanup(self):
        versions = self.add_versions()
        self.write_target(b'unknown')
        with self.assertRaises(ValueError):
            self.cleanup(keep=0, delete=True)
        self.assertTrue(all(p.exists() for p in versions))

    def test_target_changes_after_plan_no_deletions(self):
        versions = self.add_versions()
        real_snapshot = cli.target_snapshot
        calls = 0

        def changed(path):
            nonlocal calls
            calls += 1
            if calls == 2:
                self.write_target(self.raw + b'changed')
            return real_snapshot(path)

        with patch('patch.target_snapshot', side_effect=changed):
            with self.assertRaises(ValueError):
                self.cleanup(keep=0, delete=True)
        self.assertTrue(all(p.exists() for p in versions))

    def test_store_lock_rejects_symlink(self):
        root = cli.store_root(create=True)
        (root / '.lock').symlink_to(self.path)
        with self.assertRaises(OSError):
            cli.handle(self.path, 'apply')
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_invalid_cleanup_arguments(self):
        for arguments in (['cleanup', '--keep', '-1'], ['status', '--delete'],
                          ['cleanup', '--target', 'agy'], ['apply', '--keep', '2']):
            result = subprocess.run([sys.executable, cli.__file__, *arguments],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn('Traceback', result.stderr)

    def test_cleanup_works_without_discovered_clients(self):
        result = subprocess.run([sys.executable, cli.__file__, 'cleanup'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn('No central backups', result.stdout)

    def test_prune_missing_overrides_keep_but_preserves_live_targets(self):
        versions = self.add_versions()
        other = self.home / 'live'
        other.write_bytes(self.raw)
        other.chmod(0o755)
        cli.handle(other, 'apply')
        self.path.unlink()
        output = self.cleanup(prune_missing=True)
        self.assertIn('missing target', output)
        self.assertTrue(all(p.exists() for p in versions))
        self.cleanup(prune_missing=True, delete=True)
        self.assertTrue(all(not p.exists() for p in versions))
        self.assertEqual(len(list(cli.backup_dir(other).glob('*.bak'))), 1)
        cli.handle(other, 'restore')
        self.assertEqual(other.read_bytes(), self.raw)

    def test_cleanup_waits_for_store_writer(self):
        versions = self.add_versions()
        command = ('import patch; print("ready", flush=True); '
                   'patch.cleanup(keep=0, delete=True)')
        with cli.file_lock(cli.store_root() / '.lock'):
            process = subprocess.Popen([sys.executable, '-u', '-c', command],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.addCleanup(lambda: process.kill() if process.poll() is None else None)
            self.assertEqual(process.stdout.readline().strip(), 'ready')
            with self.assertRaises(subprocess.TimeoutExpired):
                process.communicate(timeout=0.2)
            self.assertTrue(all(p.exists() for p in versions))
        _, error = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 0, error)
        self.assertEqual([p.exists() for p in versions], [False, False, False, True])

    def test_metadata_symlink_prevents_cleanup(self):
        versions = self.add_versions()
        record = cli.backup_dir(self.path) / 'target.json'
        record.unlink()
        record.symlink_to(self.path)
        with self.assertRaises(ValueError):
            self.cleanup(delete=True)
        self.assertTrue(all(p.exists() for p in versions))

    def test_backup_sync_failure_never_changes_target(self):
        real_sync = cli.sync_directory

        def fail_when_syncing_store(path):
            if path.name == 'backups':
                raise OSError('simulated fsync failure')
            real_sync(path)

        with patch('patch.sync_directory', side_effect=fail_when_syncing_store):
            with self.assertRaises(OSError):
                cli.handle(self.path, 'apply')
        self.assertEqual(self.path.read_bytes(), self.raw)
