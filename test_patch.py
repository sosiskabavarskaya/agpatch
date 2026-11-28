import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from patch import handle, backup_dir, OLD, NEW, targets, digest


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        environment = patch.dict(os.environ, {'XDG_DATA_HOME': str(Path(self.tmp.name) / 'data')})
        environment.start()
        self.addCleanup(environment.stop)
        self.p = Path(self.tmp.name) / 'agy'
        self.raw = b'\x7fELF' + OLD + b'_' + OLD
        self.p.write_bytes(self.raw)
        self.p.chmod(0o755)
        self.mock = patch('patch.os.geteuid', return_value=os.getuid())
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def test_roundtrip(self):
        handle(self.p, 'status')
        handle(self.p, 'apply')
        self.assertEqual(self.p.read_bytes(), self.raw.replace(OLD, NEW))
        self.assertEqual(self.p.stat().st_mode & 0o777, 0o755)
        handle(self.p, 'apply')
        handle(self.p, 'restore')
        self.assertEqual(self.p.read_bytes(), self.raw)
        self.assertTrue((backup_dir(self.p) / (digest(self.raw) + '.bak')).exists())

    def test_updated(self):
        handle(self.p, 'apply')
        new = self.raw + b'update'
        self.p.write_bytes(new)
        handle(self.p, 'apply')
        self.assertEqual(len(list(backup_dir(self.p).glob('*.bak'))), 2)
        handle(self.p, 'restore')
        self.assertEqual(self.p.read_bytes(), new)

    def test_unknown(self):
        for raw in (b'\x7fELFunknown', self.raw + NEW, b'not ELF'):
            self.p.write_bytes(raw)
            with self.assertRaises(ValueError):
                handle(self.p, 'apply')
            self.assertEqual(self.p.read_bytes(), raw)

    def test_legacy(self):
        self.p.with_name('agy.bak').write_bytes(self.raw)
        self.p.write_bytes(self.raw.replace(OLD, NEW))
        handle(self.p, 'restore')
        self.assertEqual(self.p.read_bytes(), self.raw)

    def test_no_matching_backup(self):
        self.p.write_bytes(self.raw.replace(OLD, NEW))
        with self.assertRaises(ValueError):
            handle(self.p, 'restore')

    def test_running(self):
        with patch('patch.running', return_value=True):
            with self.assertRaises(ValueError):
                handle(self.p, 'apply')
        self.assertEqual(self.p.read_bytes(), self.raw)

    def test_discovery(self):
        home = self.p.parent
        desktop = home / '.antigravity-server/bin/new/language_server'
        desktop.parent.mkdir(parents=True)
        desktop.touch()
        self.assertEqual(list(targets('all', home)), [desktop])


if __name__ == '__main__':
    unittest.main()
