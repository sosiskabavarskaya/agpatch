#!/usr/bin/env python3
"""Build a deterministic, allowlisted install archive using only stdlib."""
import gzip
import hashlib
import io
import re
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ('patch.py', 'install.sh', 'uninstall.sh', 'README.md', 'LICENSE',
         'NOTICE.md', 'CHANGELOG.md')


def build():
    version = re.search(r"^VERSION = '([0-9]+\.[0-9]+\.[0-9]+)'$",
                        (ROOT / 'patch.py').read_text(), re.M).group(1)
    name = f'agpatch-{version}-linux'
    destination = ROOT / 'dist'
    destination.mkdir(exist_ok=True)
    output = destination / f'{name}.tar.gz'
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for filename in FILES:
            path = ROOT / filename
            if path.is_symlink() or not path.is_file():
                raise ValueError(f'Unsafe release input: {filename}')
            data = path.read_bytes()
            info = tarfile.TarInfo(f'{name}/{filename}')
            info.size = len(data)
            info.mode = 0o755 if filename.endswith('.sh') or filename == 'patch.py' else 0o644
            info.mtime = 0
            archive.addfile(info, io.BytesIO(data))
    with output.open('wb') as stream:
        with gzip.GzipFile(filename='', mode='wb', fileobj=stream, mtime=0) as zipped:
            zipped.write(buffer.getvalue())
    checksum = hashlib.sha256(output.read_bytes()).hexdigest()
    (destination / 'SHA256SUMS').write_text(f'{checksum}  {output.name}\n', encoding='ascii')
    print(output.name)


if __name__ == '__main__':
    build()
