"""Rasterize the reviewed neutral vector; macOS's existing asset tools only."""
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
SIZES = {'16x16': 16, '16x16@2x':32, '32x32':32, '32x32@2x':64,
         '128x128':128,'128x128@2x':256,'256x256':256,'256x256@2x':512,
         '512x512':512,'512x512@2x':1024}

def strip_png(raw):
    assert raw[:8] == b'\x89PNG\r\n\x1a\n'
    out = bytearray(raw[:8])
    p = 8
    while p < len(raw):
        n = struct.unpack_from('>I', raw, p)[0]
        kind = raw[p+4:p+8]
        chunk = raw[p+4:p+8+n]
        assert zlib.crc32(chunk) & 0xffffffff == struct.unpack_from('>I', raw, p+8+n)[0]
        if kind in (b'IHDR', b'PLTE', b'tRNS', b'sRGB', b'IDAT', b'IEND'):
            out += raw[p:p+12+n]
        p += 12+n
    assert p == len(raw)
    return bytes(out)

def strip_icns(raw):
    assert raw[:4] == b'icns' and struct.unpack_from('>I', raw, 4)[0] == len(raw)
    payload = bytearray()
    p = 8
    while p < len(raw):
        n = struct.unpack_from('>I', raw, p+4)[0]
        kind = raw[p:p+4]
        image = raw[p+8:p+n]
        assert n >= 8 and p+n <= len(raw)
        if image.startswith(b'\x89PNG\r\n\x1a\n'):
            image = strip_png(image)
        if kind != b'info':
            payload += kind + struct.pack('>I', len(image)+8) + image
        p += n
    assert p == len(raw)
    return b'icns' + struct.pack('>I', len(payload)+8) + payload

def main():
    with tempfile.TemporaryDirectory(prefix='neutral-open-icon-') as td:
        temp = Path(td)
        full = temp/'full.png'
        subprocess.run(['/usr/bin/sips','-s','format','png',str(HERE/'ProseformOpen.svg'),'--out',str(full)], check=True, capture_output=True)
        iconset = temp/'ProseformOpen.iconset'
        iconset.mkdir()
        for name, size in SIZES.items():
            target = iconset/f'icon_{name}.png'
            subprocess.run(['/usr/bin/sips','-z',str(size),str(size),str(full),'--out',str(target)],check=True,capture_output=True)
            target.write_bytes(strip_png(target.read_bytes()))
            assert struct.unpack_from('>II', target.read_bytes(), 16) == (size,size)
        result=temp/'ProseformOpen.icns'
        subprocess.run(['/usr/bin/iconutil','-c','icns',str(iconset),'-o',str(result)], check=True)
        raw=strip_icns(result.read_bytes())
        assert raw[:4]==b'icns' and struct.unpack_from('>I',raw,4)[0]==len(raw)
        (HERE/'ProseformOpen.icns').write_bytes(raw)

if __name__=='__main__':
    main()
