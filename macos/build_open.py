#!/usr/bin/env python3
"""Build one local ad-hoc Proseform Open Mac review app. Never installs/uploads."""
import argparse
import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
MAC=ROOT/'macos'
APP_NAME='Proseform Open'
BUNDLE_ID='app.proseform.open'
MIN_MACOS='15.4'
TARGET='arm64-apple-macos'+MIN_MACOS
PYINSTALLER_VERSION='6.22.3'
ASSETS=('proseform.html','astra.css','astra.js','astra-collection.json','proseform_demo_assets.json')


def run(*command, **kwargs):
    subprocess.run([str(x) for x in command],check=True,**kwargs)


def hash_file(path):
    with path.open('rb') as stream:return hashlib.sha256(stream.read()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description='Stage a local ad-hoc review app for Apple Silicon Mac. No installation or public distribution is performed.')
    parser.parse_args()
    if sys.platform!='darwin' or platform.machine()!='arm64':
        raise SystemExit('The local review build requires Apple Silicon macOS.')
    if any(not (ROOT/name).is_file() for name in ASSETS):
        raise SystemExit('Reviewed public source assets are missing.')
    for path in (MAC/'ProseformOpen.swift',MAC/'ProseformOpen.icns',ROOT/'LICENSE',ROOT/'NOTICE.md',MAC/'ThirdParty/inventory.json'):
        if not path.is_file():raise SystemExit('A reviewed source or local notice file is missing.')
    notices=MAC/'ThirdParty'
    if any(p.is_symlink() for p in notices.rglob('*')):
        raise SystemExit('Third-party notice folder contains a link.')
    # Preserve the venv executable's entry path. Resolving its usual symlink
    # to the base interpreter drops that venv's site-packages.
    python=Path(os.environ.get('PROSEFORM_BUILD_PYTHON',sys.executable)).expanduser().absolute()
    if not python.is_file():raise SystemExit('Select an existing compatible Python build environment.')
    # No downloads or package installation. Explicitly validate the existing
    # packager instead of silently installing a different version.
    run(python,'-B','-c',f'import PyInstaller,platform; assert PyInstaller.__version__ == "{PYINSTALLER_VERSION}" and platform.machine()=="arm64"')
    tag=datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
    destination=ROOT/'build'/'macos-open'/tag
    destination.mkdir(mode=0o700,parents=True,exist_ok=False)
    work=destination/'work';work.mkdir()
    marker=work/'public-native-edition.json'
    marker.write_text(json.dumps({'format':1,'edition':'proseform-public-v2-mac'}))
    app=destination/(APP_NAME+'.app')
    contents=app/'Contents';executables=contents/'MacOS';resources=contents/'Resources'
    executables.mkdir(parents=True);resources.mkdir()
    # Scope the child build environment to standard paths and known locale;
    # never embed an API key, user provider settings or prior private app.
    build_env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin',
               'TMPDIR':os.environ.get('TMPDIR','/tmp'),'LANG':'en_US.UTF-8',
               'MACOSX_DEPLOYMENT_TARGET':MIN_MACOS}
    data=[]
    for name in ASSETS:data+=['--add-data',str(ROOT/name)+':.']
    data+=['--add-data',str(marker)+':.']
    run(python,'-B','-m','PyInstaller','--noconfirm','--clean','--onefile',
        '--name','proseform-open-backend','--paths',ROOT,
        *data,'--distpath',work/'dist','--workpath',work/'pyinstaller',
        '--specpath',work,ROOT/'proseform_public.py',env=build_env)
    backend=resources/'proseform-open-backend'
    shutil.copy2(work/'dist/proseform-open-backend',backend)
    shell=executables/'ProseformOpen'
    run('/usr/bin/xcrun','swiftc','-parse-as-library','-O','-target',TARGET,
        '-module-name','ProseformOpen',
        '-file-prefix-map',f'{ROOT}=/build/source',
        '-file-prefix-map',f'{Path.home()}=/build/user',
        '-o',shell,MAC/'ProseformOpen.swift',env=build_env)
    shutil.copy2(MAC/'ProseformOpen.icns',resources/'ProseformOpen.icns')
    shutil.copy2(ROOT/'LICENSE',resources/'LICENSE')
    shutil.copy2(ROOT/'NOTICE.md',resources/'NOTICE.md')
    shutil.copytree(notices,resources/'ThirdParty')
    info={
        'CFBundleIdentifier':BUNDLE_ID,'CFBundleName':APP_NAME,'CFBundleDisplayName':APP_NAME,
        'CFBundleExecutable':'ProseformOpen','CFBundlePackageType':'APPL',
        'CFBundleShortVersionString':'0.1.0','CFBundleVersion':'1',
        'CFBundleIconFile':'ProseformOpen.icns','LSMinimumSystemVersion':MIN_MACOS,
        'NSHighResolutionCapable':True,'NSAppTransportSecurity':{'NSAllowsLocalNetworking':True}
    }
    with (contents/'Info.plist').open('wb') as stream:plistlib.dump(info,stream)
    (contents/'PkgInfo').write_text('APPL????')
    # The private review build should not encode the developer's absolute home
    # or source path. Any match is a fail-closed build, not a public release.
    for file in (shell,backend):
        raw=file.read_bytes()
        if str(ROOT).encode() in raw or str(Path.home()).encode() in raw:
            raise SystemExit('A compiled artifact contains an absolute developer path; hold it for review.')
    run('/usr/bin/codesign','--force','--sign','-',backend)
    run('/usr/bin/codesign','--force','--sign','-',app)
    run('/usr/bin/codesign','--verify','--deep','--strict','--verbose=2',app)
    receipt={'local_ad_hoc_review_only':True,'notarized':False,'installed':False,'published':False,
             'bundle_id':BUNDLE_ID,'target':TARGET,'shell_sha256':hash_file(shell),
             'backend_sha256':hash_file(backend),'icon_sha256':hash_file(resources/'ProseformOpen.icns')}
    (destination/'stage-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print('Local ad-hoc review app (not installed or distributed):',app)
    print('Review dependency notices and obtain Developer ID signing/notarization before a downloadable public binary.')
    return 0


if __name__=='__main__':raise SystemExit(main())
