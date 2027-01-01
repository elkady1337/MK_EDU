import os
import stat
import tempfile
import time
from io import BytesIO
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from odoo.tests.common import TransactionCase


@skipUnless(os.name == 'nt', 'Windows-specific filestore tests')
class TestWindowsStore(TransactionCase):
    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.attach = self.env['ir.attachment']
        mock = patch.object(type(self.attach), '_filestore', return_value=str(self.root))
        mock.start()
        self.addCleanup(mock.stop)
        self.name = 'ab/' + 'ab' * 20
        self.path = self.root / self.name
        self.marker = self.root / 'checklist' / self.name

    def test_expired_and_fresh(self):
        self.attach._file_write(self.name, BytesIO(b'test'))
        self.assertFalse(self.path.stat().st_mode & stat.S_IWRITE)
        self.attach._gc_file_store_unsafe(1800)
        self.assertTrue(self.path.exists())
        old = time.time() - 3650
        os.utime(self.marker, (old, old))
        # Production GC releases row locks with a commit. Keep the test transaction isolated.
        with patch.object(self.env.cr, 'commit', return_value=None):
            self.attach._gc_file_store_unsafe(1800)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.path.with_suffix('.__gc').exists())

    def test_concurrent_writer(self):
        original = os.replace

        def race(src, dst):
            if Path(dst) == self.path and not self.path.exists():
                self.path.parent.mkdir(exist_ok=True)
                self.path.write_bytes(b'correct')
                self.path.chmod(stat.S_IREAD)
                raise PermissionError()
            return original(src, dst)

        with patch('os.replace', side_effect=race):
            self.attach._file_write(self.name, BytesIO(b'correct'))
        self.assertEqual(self.path.read_bytes(), b'correct')
        with self.assertRaises(RuntimeError):
            self.attach._file_write(self.name, BytesIO(b'different'))
        self.assertEqual(self.path.read_bytes(), b'correct')

    def test_recovery_conflict(self):
        self.attach._file_write(self.name, BytesIO(b'current'))
        marker = self.marker.with_suffix('.__gc')
        self.marker.rename(marker)
        os.utime(marker, (1, 1))
        self.path.with_suffix('.__gc').write_bytes(b'other')
        with self.assertRaises(RuntimeError):
            self.attach._gc_file_store_unsafe(1800)
        self.assertEqual(self.path.read_bytes(), b'current')
        self.assertFalse(self.path.stat().st_mode & stat.S_IWRITE)



