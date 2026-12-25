#!/usr/bin/env python3
"""Offline inventory of the actual reviewed PyInstaller backend and Swift shell.

Run using the same cached Python/PyInstaller as the build. This script reads
only the supplied executable, extracts Mach-O members to disposable files for
otool, and emits machine-readable inventory; never starts either executable.
It intentionally reports unknown dependencies as unresolved, not 'cleared'.
"""
import argparse
import hashlib
import importlib.metadata
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile
from PyInstaller.archive.readers import CArchiveReader

HERE = Path(__file__).resolve().parent
NOTICE_DIR = HERE/'ThirdParty'
SHA = lambda data: hashlib.sha256(data).hexdigest()
APP_MODULES = {p.stem for p in HERE.parent.glob('*.py')}
PYI_MODULES = {'_missing_stdlib_info','_sysconfigdata__darwin_darwin'}

def dependencies(path):
    invocation = subprocess.run(['/usr/bin/otool','-L',str(path)],check=True,capture_output=True,text=True)
    lines=[]
    for line in invocation.stdout.splitlines():
        if line.startswith('\t'):
            dep=line.strip().partition(' (compatibility version')[0]
            # Treat any non-system absolute build path as unresolved and mask
            # the private machine's path from review/public output.
            if dep.startswith('/') and not dep.startswith(('/usr/lib/', '/System/Library/')):
                dep='<non-system absolute path>/' + Path(dep).name
            lines.append(dep)
    return sorted(set(lines))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--backend',type=Path,required=True)
    p.add_argument('--wrapper',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if sys.version_info[:3]!=(3,15,2) or importlib.metadata.version('PyInstaller')!='6.22.3':
        raise SystemExit('Expected pinned Python 3.15.2 / PyInstaller 6.22.3')
    if not args.backend.is_file() or not args.wrapper.is_file():
        raise SystemExit('Both existing executables required')
    archive=CArchiveReader(str(args.backend))
    if 'PYZ.pyz' not in archive.toc or 'base_library.zip' not in archive.toc:
        raise SystemExit('Not the expected frozen Python archive')
    pyz=archive.open_embedded_archive('PYZ.pyz')
    roots={name.split('.')[0] for name in pyz.toc}
    unknown_modules=sorted(roots-set(sys.stdlib_module_names)-APP_MODULES-PYI_MODULES)
    unresolved=[f'Unexpected frozen module: {x}' for x in unknown_modules]
    private_names={'proseform_drive','proseform_gemini','proseform_native'}
    for name in roots&private_names:
        unresolved.append(f'Private module must not be bundled: {name}')
    for name in archive.toc:
        if name.endswith(('.png','.jpg','.jpeg','.mp3','.wav','.ogg','.m4a','.gguf','.safetensors','.ttf','.woff','.woff2')):
            unresolved.append(f'Unexpected binary media/model/font asset: {name}')
    binary_items=[]
    member_list=[]
    with tempfile.TemporaryDirectory(prefix='pf-open-macho-notices-') as td:
        for index,(name,info) in enumerate(archive.toc.items()):
            _,compressed_len,size,compressed,kind=info
            row={'name':name,'kind':kind,'size':size}
            if kind=='b':
                data=archive.extract(name)
                assert len(data)==size
                member=Path(td)/f'member-{index}'
                member.write_bytes(data)
                row['sha256']=SHA(data)
                row['loads']=dependencies(member)
                row['architecture']=subprocess.run(['/usr/bin/lipo','-archs',str(member)],capture_output=True,text=True,check=True).stdout.strip()
                if name.startswith('Python.framework/') and name.endswith('/Python'):
                    row['component']='CPython 3.15.2'
                elif name.startswith('python3.15/lib-dynload/') and name.endswith('.so'):
                    module=Path(name).name.split('.')[0]
                    if module in sys.stdlib_module_names:
                        row['component']='CPython 3.15.2 extension'
                    else:
                        unresolved.append(f'Unexpected Python extension {name}')
                elif name in ('libssl.3.dylib','libcrypto.3.dylib'):
                    row['component']='OpenSSL 3.5.9'
                elif name in ('libzstd.1.dylib','libzstd.1.5.7.dylib'):
                    row['component']='Zstandard 1.5.7'
                else:
                    unresolved.append(f'Unexpected binary: {name}')
                binary_items.append(row)
            member_list.append(row)
    wrapper_loads=dependencies(args.wrapper)
    back_loads=dependencies(args.backend)
    names={Path(x['name']).name for x in binary_items}
    for component,loads in [('Swift wrapper',wrapper_loads),('PyInstaller bootloader',back_loads)]+[(x['name'],x['loads']) for x in binary_items]:
        for dep in loads:
            if dep.startswith(('/usr/lib/','/System/Library/')):
                continue
            if dep.startswith(('@loader_path/','@rpath/','@executable_path/')) and Path(dep).name in names:
                continue
            unresolved.append(f'Unresolved load reference in {component}: {dep}')
    base=zipfile.ZipFile(io.BytesIO(archive.extract('base_library.zip')))
    base_names=sorted(base.namelist())
    # No arbitrary unpacking nor execution; record names and actual hashes.
    report={'schema':1,'stage':'frozen-artifact-review','python':'3.15.2','pyinstaller':'6.22.3',
      'backend_sha256':SHA(args.backend.read_bytes()),'wrapper_sha256':SHA(args.wrapper.read_bytes()),
      'backend_loads':back_loads,'wrapper_loads':wrapper_loads,
      'archive_members':member_list,'base_library_members':base_names,'pyz_modules':sorted(pyz.toc),
      'notice_files':{f.name:SHA(f.read_bytes()) for f in sorted(NOTICE_DIR.iterdir()) if f.is_file() and f.name!='inventory.json'},
      'unresolved':sorted(set(unresolved))}
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(f"{len(member_list)} archive members, {len(binary_items)} Mach-O members, {len(pyz.toc)} PYZ modules, {len(base_names)} base zip paths; {len(report['unresolved'])} automatic review items")

if __name__=='__main__':
    main()
