import os
import re
import stat
import time
from pathlib import Path

from odoo import api, models
from odoo.addons.base.models.ir_attachment import GC_FILE_SUFFIX


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    @api.model
    def _file_write(self, fname, bin_value):
        try:
            return super()._file_write(fname, bin_value)
        except PermissionError:
            if os.name != 'nt' or not os.path.isfile(self._full_path(fname)):
                raise
            # A concurrent worker may have committed the same blob. Let Odoo
            # verify equality on its normal existing-file path before accepting.
            bin_value.seek(0)
            return super()._file_write(fname, bin_value)

    def _gc_file_store_unsafe(self, grace_period):
        if os.name != 'nt':
            return super()._gc_file_store_unsafe(grace_period)
        # Windows refuses to unlink read-only files, even after a rename.
        # Only prepare items on Odoo's own GC checklist and old upload temps.
        root = Path(self._filestore()).resolve()
        cutoff = time.time() - grace_period
        restore = set()

        def prepare(path):
            if path.resolve() != path or not path.is_file():
                return
            info = path.stat()
            if info.st_nlink == 1 and not info.st_mode & stat.S_IWRITE:
                path.chmod(stat.S_IREAD | stat.S_IWRITE)
                restore.add(path)

        try:
            markers = list((root / 'checklist').glob('??/*'))
            names = [m.parent.name + '/' + m.name.removesuffix(GC_FILE_SUFFIX) for m in markers]
            referenced = set()
            for offset in range(0, len(names), 1000):
                referenced.update(self.search([('store_fname', 'in', names[offset:offset+1000])]).mapped('store_fname'))
            for marker in markers:
                name = marker.name.removesuffix(GC_FILE_SUFFIX)
                if (not re.fullmatch(r'[0-9a-f]{40}', name) or name[:2] != marker.parent.name
                        or not marker.is_file() or marker.stat().st_mtime >= cutoff):
                    continue
                path = root / marker.parent.name / name
                moved = path.with_name(name + GC_FILE_SUFFIX)
                if marker.name.endswith(GC_FILE_SUFFIX) and moved.exists() and path.exists():
                    with path.open('rb') as current, moved.open('rb') as old:
                        if not self._same_content(current, old):
                            raise RuntimeError('Conflicting filestore recovery files')
                if marker.parent.name + '/' + name in referenced and not marker.name.endswith(GC_FILE_SUFFIX):
                    continue
                prepare(path)
                prepare(moved)
                if moved in restore:
                    restore.add(path)
                if path in restore:
                    restore.add(moved)
            for path in (root / 'upload').glob('*'):
                if path.is_file() and path.stat().st_mtime < cutoff:
                    prepare(path)
            return super()._gc_file_store_unsafe(grace_period)
        finally:
            for path in restore:
                if path.resolve() == path and path.is_file():
                    path.chmod(stat.S_IREAD)

