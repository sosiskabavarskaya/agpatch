"""Regression coverage for the v2.1.0 audit, using isolated synthetic data."""
import contextlib
import errno
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import patch as cli


class AuditRegressionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='agpatch-regression-')
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        environment = patch.dict(os.environ, {'XDG_DATA_HOME': str(self.home / 'data')})
        environment.start()
        self.addCleanup(environment.stop)
        self.path = self.home / 'client/backend'
        self.path.parent.mkdir()
        self.raw = b'\x7fELF-ineligible-synthetic'
        self.path.write_bytes(self.raw)
        self.path.chmod(0o755)

    def apply(self):
        with contextlib.redirect_stdout(io.StringIO()):
            cli.handle(self.path, 'apply')
        return next(cli.backup_dir(self.path).glob('*.bak'))

    def cleanup(self, **kwargs):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.cleanup(**kwargs)
        return output.getvalue()

    def test_permission_denied_target_never_pruned(self):
        backup = self.apply()
        self.path.parent.chmod(0)
        try:
            with self.assertRaises(PermissionError):
                self.cleanup(delete=True, prune_missing=True)
        finally:
            self.path.parent.chmod(0o700)
        self.assertTrue(backup.exists())
        self.assertEqual(backup.read_bytes(), self.raw)

    def test_io_error_aborts_before_any_deletion(self):
        backup = self.apply()
        other = self.home / 'other'
        other.write_bytes(self.raw + b'other')
        other.chmod(0o755)
        with contextlib.redirect_stdout(io.StringIO()):
            cli.handle(other, 'apply')
        other.unlink()
        all_backups = list(cli.store_root().glob('*/*.bak'))
        real_stat = cli.checked_stat

        def fail(path):
            if path == self.path:
                raise OSError(errno.EIO, 'simulated I/O error')
            return real_stat(path)

        with patch('patch.checked_stat', side_effect=fail):
            with self.assertRaises(OSError):
                self.cleanup(delete=True, keep=0, prune_missing=True)
        self.assertTrue(all(p.exists() for p in all_backups))
        self.assertTrue(backup.exists())

    def test_permission_error_during_recheck_cancels_plan(self):
        backup = self.apply()
        self.path.unlink()
        real_snapshot = cli.target_snapshot
        calls = 0

        def inaccessible(path):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise PermissionError('target became inaccessible')
            return real_snapshot(path)

        with patch('patch.target_snapshot', side_effect=inaccessible):
            with self.assertRaises(PermissionError):
                self.cleanup(delete=True, prune_missing=True)
        self.assertTrue(backup.exists())

    def test_not_a_directory_is_not_absence(self):
        backup = self.apply()
        self.path.unlink()
        self.path.with_name('.backend.wslpatch.lock').unlink()
        self.path.parent.rmdir()
        self.path.parent.write_text('now a regular file')
        with self.assertRaises(NotADirectoryError):
            self.cleanup(delete=True, prune_missing=True)
        self.assertTrue(backup.exists())

    def test_unrelated_corrupt_copy_does_not_block_restore(self):
        backup = self.apply()
        corrupt = backup.parent / ('0' * 64 + '.bak')
        corrupt.write_bytes(b'unrelated corruption')
        warnings = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(warnings):
            cli.handle(self.path, 'restore')
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertIn('Warning: skipping backup', warnings.getvalue())
        self.assertTrue(corrupt.exists())

    def test_bad_central_copy_does_not_block_valid_legacy_restore(self):
        backup = self.apply()
        backup.write_bytes(b'corrupt central original')
        legacy = self.path.with_name('backend.bak')
        legacy.write_bytes(self.raw)
        warnings = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(warnings):
            cli.handle(self.path, 'restore')
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual(legacy.read_bytes(), self.raw)
        self.assertEqual(backup.read_bytes(), b'corrupt central original')
        self.assertIn('central import failed', warnings.getvalue())

    def test_no_valid_copy_restore_fails_without_changing_target(self):
        backup = self.apply()
        backup.write_bytes(b'bad')
        before = self.path.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(ValueError, 'No matching original backup'):
                cli.handle(self.path, 'restore')
        self.assertEqual(self.path.read_bytes(), before)

    def test_crash_staging_files_preview_and_cleanup(self):
        command = '''import os, sys, tempfile
from pathlib import Path
import patch
phase, old, target = sys.argv[1:]
if old == 'yes':
    make = tempfile.mkstemp
    def old_style(**kwargs):
        kwargs['prefix'] = kwargs['prefix'].removeprefix('.agpatch-').removesuffix('.tmp-') + '.'
        return make(**kwargs)
    patch.tempfile.mkstemp = old_style
replace = os.replace
def interrupted(src, dst):
    if (phase == 'metadata' and Path(dst).name == 'target.json') or (phase == 'backup' and str(dst).endswith('.bak')):
        os._exit(23)
    replace(src, dst)
patch.os.replace = interrupted
patch.handle(Path(target), 'apply')
'''
        for phase in ('metadata', 'backup'):
            for old in ('yes', 'no'):
                with self.subTest(phase=phase, legacy_names=old):
                    data_home = self.home / f'{phase}-{old}'
                    with patch.dict(os.environ, {'XDG_DATA_HOME': str(data_home)}):
                        self.path.write_bytes(self.raw)
                        result = subprocess.run([sys.executable, '-c', command, phase, old, str(self.path)],
                                                capture_output=True, text=True)
                        self.assertEqual(result.returncode, 23, result.stderr)
                        self.assertEqual(self.path.read_bytes(), self.raw)
                        folder = cli.backup_dir(self.path)
                        staging = [p for p in folder.iterdir() if cli.STAGING.fullmatch(p.name)]
                        self.assertEqual(len(staging), 1)
                        if phase == 'backup':
                            # A retry can succeed while a previous crashed write remains.
                            self.apply()
                        self.assertIn('interrupted write', self.cleanup())
                        self.assertTrue(staging[0].exists())
                        self.cleanup(delete=True)
                        self.assertFalse(staging[0].exists())
                        self.apply()
                        with contextlib.redirect_stdout(io.StringIO()):
                            cli.handle(self.path, 'restore')
                        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_unknown_entry_aborts_even_with_recognized_staging(self):
        backup = self.apply()
        stage = backup.parent / ('.agpatch-' + backup.name + '.tmp-abcdefgh')
        stage.write_bytes(b'incomplete')
        unknown = backup.parent / 'notes.txt'
        unknown.write_text('do not delete')
        with self.assertRaises(ValueError):
            self.cleanup(delete=True)
        self.assertTrue(stage.exists())
        self.assertTrue(backup.exists())
        self.assertTrue(unknown.exists())

    def test_staging_symlink_rejected_and_not_deleted(self):
        backup = self.apply()
        stage = backup.parent / ('.agpatch-' + backup.name + '.tmp-abcdefgh')
        stage.symlink_to(self.path)
        with self.assertRaises(ValueError):
            self.cleanup(delete=True)
        self.assertTrue(stage.is_symlink())
        self.assertTrue(backup.exists())

    def test_real_backups_without_metadata_are_never_removed(self):
        backup = self.apply()
        (backup.parent / 'target.json').unlink()
        with self.assertRaises(ValueError):
            self.cleanup(delete=True, prune_missing=True)
        self.assertTrue(backup.exists())

    def test_migration_fits_memory_for_one_backup_not_whole_history(self):
        folder = cli.legacy_dir(self.path)
        folder.mkdir(mode=0o700)
        for index in range(6):
            candidate = folder / 'new'
            with candidate.open('wb') as stream:
                stream.write(self.raw + str(index).encode())
                stream.truncate(16 * 1024 * 1024)
            sha = hashlib.sha256()
            with candidate.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    sha.update(block)
            candidate.rename(folder / (sha.hexdigest() + '.bak'))
        command = ('import resource, sys; from pathlib import Path; import patch; '
                   'resource.setrlimit(resource.RLIMIT_AS, (96*1024*1024, 96*1024*1024)); '
                   'patch.handle(Path(sys.argv[1]), "migrate")')
        result = subprocess.run([sys.executable, '-c', command, str(self.path)],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(list(cli.backup_dir(self.path).glob('*.bak'))), 6)
        self.assertEqual(len(list(folder.glob('*.bak'))), 6)
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_migration_revalidates_legacy_during_second_pass(self):
        for suffix in ('.bak', '.wslpatch.bak'):
            self.path.with_name(self.path.name + suffix).write_bytes(self.raw)
        real_read = cli.read_backup
        calls = 0

        def changed(source, hashed=True):
            nonlocal calls
            calls += 1
            if calls == 3:
                source.write_bytes(self.raw + b'changed')
            return real_read(source, hashed)

        with patch('patch.read_backup', side_effect=changed):
            with self.assertRaisesRegex(ValueError, 'changed during migration'):
                cli.handle(self.path, 'migrate')
        self.assertFalse(cli.backup_dir(self.path).exists())

    def test_running_executable_detected_through_parent_symlink(self):
        # A local OS executable with an inert trailer; no vendor clients involved.
        self.path.write_bytes(Path(shutil.which('sleep')).read_bytes() + b'\0' + cli.OLD)
        self.path.chmod(0o755)
        before = self.path.read_bytes()
        alias = self.home / 'alias'
        alias.symlink_to(self.path.parent, target_is_directory=True)
        process = subprocess.Popen([str(self.path), '30'])
        try:
            self.assertTrue(cli.running(self.path))
            self.assertTrue(cli.running(alias / self.path.name))
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, 'Backend is running'):
                    cli.handle(alias / self.path.name, 'apply')
            self.assertEqual(self.path.read_bytes(), before)
        finally:
            process.terminate()
            process.wait(timeout=5)

    def test_running_replaced_inode_still_detected(self):
        executable = Path(shutil.which('sleep')).read_bytes() + b'\0' + cli.OLD
        self.path.write_bytes(executable)
        self.path.chmod(0o755)
        process = subprocess.Popen([str(self.path), '30'])
        try:
            replacement = self.home / 'replacement'
            replacement.write_bytes(executable)
            replacement.chmod(0o755)
            os.replace(replacement, self.path)
            self.assertTrue(cli.running(self.path))
        finally:
            process.terminate()
            process.wait(timeout=5)

    def test_unreadable_unrelated_copy_does_not_block_restore(self):
        backup = self.apply()
        unreadable = backup.parent / ('0' * 64 + '.bak')
        unreadable.write_bytes(b'unreadable')
        unreadable.chmod(0)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cli.handle(self.path, 'restore')
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertTrue(unreadable.exists())
