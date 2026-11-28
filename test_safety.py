"""Regression tests use synthetic bytes only; never installed vendor binaries."""
import hashlib
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import patch as cli
from scripts.build_release import ROOT, FILES, build


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        environment = patch.dict(os.environ, {'XDG_DATA_HOME': str(Path(self.temp.name) / 'data')})
        environment.start()
        self.addCleanup(environment.stop)
        self.path = Path(self.temp.name) / 'backend'
        self.raw = b'\x7fELF-test-' + cli.OLD
        self.path.write_bytes(self.raw)
        self.path.chmod(0o755)

    def test_private_backup_and_restore_mode(self):
        cli.handle(self.path, 'apply')
        backup = next(cli.candidates(self.path))
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertEqual(backup.parent.stat().st_mode & 0o777, 0o700)
        cli.handle(self.path, 'restore')
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o755)

    def test_target_symlink(self):
        link = self.path.with_name('link')
        link.symlink_to(self.path)
        with self.assertRaises(ValueError):
            cli.handle(link, 'apply')
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_target_hardlink(self):
        os.link(self.path, self.path.with_name('link'))
        with self.assertRaises(ValueError):
            cli.handle(self.path, 'apply')

    def test_lock_symlink(self):
        lock = self.path.with_name('.backend.wslpatch.lock')
        lock.symlink_to(self.path)
        with self.assertRaises(OSError):
            cli.handle(self.path, 'apply')
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_lock_fifo(self):
        os.mkfifo(self.path.with_name('.backend.wslpatch.lock'))
        with self.assertRaises(ValueError):
            cli.handle(self.path, 'apply')

    def test_unsafe_modes(self):
        for mode in (0o777, 0o4755, 0o2755):
            self.path.chmod(mode)
            with self.assertRaises(ValueError):
                cli.handle(self.path, 'apply')

    def test_foreign_owner(self):
        with patch('patch.os.geteuid', return_value=self.path.stat().st_uid + 1):
            with self.assertRaises(ValueError):
                cli.handle(self.path, 'apply')

    def test_root_refused(self):
        with patch('patch.os.geteuid', return_value=0):
            with self.assertRaises(ValueError):
                cli.handle(self.path, 'apply')

    def test_xattr_rejected(self):
        os.setxattr(self.path, 'user.agpatch-test', b'test')
        with self.assertRaises(ValueError):
            cli.handle(self.path, 'apply')

    def test_backup_directory_symlink(self):
        cli.store_root(create=True)
        cli.backup_dir(self.path).symlink_to(self.path.parent, target_is_directory=True)
        with self.assertRaises(ValueError):
            cli.handle(self.path, 'apply')

    def test_corrupt_backup(self):
        cli.handle(self.path, 'apply')
        backup = next(cli.candidates(self.path))
        backup.write_bytes(b'\x7fELF-corrupt-' + cli.OLD)
        with self.assertRaises(ValueError):
            cli.handle(self.path, 'restore')
        self.assertEqual(self.path.read_bytes(), self.raw.replace(cli.OLD, cli.NEW))

    def test_hash_mismatch_keeps_target_and_cleans_temp(self):
        with self.assertRaises(ValueError):
            cli.atomic_write(self.path, b'replacement', 0o755, expected='wrong')
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_concurrent_replacement(self):
        real_replace = os.replace
        real_digest = cli.digest

        def digest_and_replace(data):
            other = self.path.with_name('other')
            other.write_bytes(data)
            other.chmod(0o755)
            real_replace(other, self.path)
            return real_digest(data)

        # Metadata is rechecked after reading the target hash (see atomic_write).
        with patch('patch.digest', side_effect=digest_and_replace):
            with self.assertRaises(ValueError):
                cli.atomic_write(self.path, b'replacement', 0o755,
                                 expected=real_digest(self.raw))
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_cli_missing_path_no_traceback(self):
        result = subprocess.run([sys.executable, str(ROOT / 'patch.py'), 'apply',
                                 '--path', str(self.path.parent / 'missing')],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', result.stderr)

    def test_refresh_and_multi_target_failure(self):
        with patch('patch.targets', return_value=[self.path, self.path.parent / 'missing']):
            with patch.object(sys, 'argv', ['agpatch', 'refresh']):
                self.assertEqual(cli.main(), 1)
        self.assertEqual(self.path.read_bytes(), self.raw.replace(cli.OLD, cli.NEW))


class DistributionTests(unittest.TestCase):
    def test_archive_and_install_roundtrip(self):
        build()
        archive = ROOT / 'dist' / f'agpatch-{cli.VERSION}-linux.tar.gz'
        first_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
        build()
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), first_hash)
        self.assertEqual((archive.parent / 'SHA256SUMS').read_text(),
                         f'{first_hash}  {archive.name}\n')
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'home'
            home.mkdir()
            with tarfile.open(archive) as bundle:
                self.assertEqual({Path(m.name).name for m in bundle}, set(FILES))
                self.assertTrue(all(m.isfile() and not m.name.startswith('/')
                                    and '..' not in Path(m.name).parts for m in bundle))
                bundle.extractall(temp)
            source = Path(temp) / f'agpatch-{cli.VERSION}-linux'
            env = dict(os.environ, HOME=str(home))
            for _ in range(2):
                subprocess.run(['bash', str(source / 'install.sh')], env=env, check=True)
            installed = home / '.local/bin/agpatch'
            self.assertEqual(subprocess.check_output([str(installed), '--version'], text=True).strip(), cli.VERSION)
            marker = home / 'keep.bak'
            marker.write_text('keep')
            subprocess.run(['bash', str(source / 'uninstall.sh')], env=env, check=True)
            self.assertFalse(installed.exists())
            self.assertEqual(marker.read_text(), 'keep')

    def test_installer_refuses_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            binary = home / '.local/bin/agpatch'
            binary.parent.mkdir(parents=True)
            victim = home / 'victim'
            victim.write_text('keep')
            binary.symlink_to(victim)
            result = subprocess.run(['bash', str(ROOT / 'install.sh')],
                                    env=dict(os.environ, HOME=temp), capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(victim.read_text(), 'keep')
