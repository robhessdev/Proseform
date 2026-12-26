"""Proseform V2 source beta: local browser, independent data, no cloud services.

Run in a foreground terminal. The single-use opening code is never sent in a
URL, written to disk, logged by the server, or accepted from a different origin.
"""
import argparse
import hmac
import fcntl
import select
import json
import os
import pwd
import re
import secrets
import stat
from itertools import chain
import sys
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from threading import Event, Lock, Thread
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from proseform_model import LocalModel, LocalModelError
from proseform_policy import NetworkPolicy, NetworkRestricted
from proseform_projects import Projects, project_handler, write
from proseform_store import LibraryLock, _write_atomic

PUBLIC_PORT = 8793
PROFILE_NAME = '.proseform-v2-public'
NATIVE_PORT = 8794
NATIVE_PROFILE_NAME = '.proseform-v2-public-mac'
NATIVE_EDITION = 'proseform-public-v2-mac'
NATIVE_MANIFEST = 'public-native-edition.json'
NATIVE_FRAME = b'PFPUBLIC1 '
NATIVE_CAPABILITY = re.compile(r'[A-Za-z0-9_-]{43}')
MARKER = 'public-profile.json'
EDITION = 'proseform-public-v2'
SESSION_HEADER = "X-Proseform-Session"
SESSION_KEY = "proseform-public-session"
TOKEN = re.compile(r'[A-Za-z0-9_-]{20,100}')
UUID = re.compile(r'[0-9a-f]{32}')
OPENING_TTL = 600


def public_home(*,native=False):
    home=Path(pwd.getpwuid(os.getuid()).pw_dir)
    if Path.home()!=home or not home.is_dir() or home.resolve()!=home:
        raise ValueError('Open Proseform under the current OS account home.')
    return home/(NATIVE_PROFILE_NAME if native else PROFILE_NAME)


def checked_tree(root):
    if not root.is_absolute() or root.resolve()!=root or (root.stat().st_mode&0o077):
        raise ValueError('The public data folder must be private and unlinked.')
    for path in chain((root,),root.rglob('*')):
        info=path.lstat()
        if (info.st_uid!=os.getuid() or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))
                or (stat.S_ISREG(info.st_mode) and info.st_nlink!=1)):
            raise ValueError('The public data folder contains a linked, special or foreign-owned item. Preserve it for review.')
    return root


def prepare_profile(root, *, expected=None,native=False):
    root=Path(root)
    if root!=(public_home(native=native) if expected is None else Path(expected)) or root.parent.resolve()!=root.parent:
        raise ValueError('Choose the separate public profile, never an existing private workspace.')
    new=False
    try:root.mkdir(mode=0o700);new=True
    except FileExistsError:pass
    if not root.is_dir() or root.is_symlink():raise ValueError('The public profile path is unavailable.')
    checked_tree(root)
    marker=root/MARKER
    edition=NATIVE_EDITION if native else EDITION
    if new:
        write(marker,dict(format=1,edition=edition,root=str(root),id=uuid4().hex))
    if not marker.is_file() or marker.stat().st_size>8192:
        raise ValueError('The public profile identity is missing; no existing data was adopted.')
    value=json.loads(marker.read_text())
    if (not isinstance(value,dict) or type(value.get('format')) is not int or value['format']!=1
            or value.get('edition')!=edition or value.get('root')!=str(root)
            or not isinstance(value.get('id'),str) or not UUID.fullmatch(value['id']) or int(value['id'],16)==0):
        raise ValueError('The public profile identity does not match; preserve existing data.')
    for area in ('Library','Backups'):
        (root/area).mkdir(mode=0o700,exist_ok=True)
        if not (root/area).is_dir():raise ValueError('The public profile contains an incomplete data directory.')
    return root


def initialize_stories(root, *, seed=None):
    """Requires the public library lock and a checked profile."""
    library=root/'Library';target=library/'Stories'
    if target.exists():
        if not target.is_dir() or not (target/'catalog.json').is_file() or not (target/'inventory.json').is_file():
            raise ValueError('Existing stories need recovery; no seed was applied.')
        Projects(target,strict=True)
        return target
    if any(p.name!='.proseform.lock' for p in library.iterdir()) or any((root/'Backups').iterdir()):
        raise ValueError('Existing or interrupted public data needs review; no new seed was applied.')
    stage=library/('preparing-stories-'+uuid4().hex);stage.mkdir(mode=0o700)
    write(stage/'catalog.json',[]);write(stage/'inventory.json',[])
    books=Projects(stage,strict=True,allow_empty=True)
    books.create('My first story')
    if seed is None:
        from proseform_demo import seed_demo
        seed=seed_demo
    demo=books.create('Signals at Low Tide',demo=True)
    demo['first']=seed(books.stores[demo['id']])
    if not any(d['id']==demo['first'] for d in books.stores[demo['id']].list()):
        raise ValueError('The starter demo is incomplete; staged files remain for review.')
    write(stage/'catalog.json',books.catalog)
    Projects(stage,strict=True)
    if target.exists():raise ValueError('An existing story catalog appeared; both copies were preserved.')
    stage.rename(target)
    return target


class PublicPolicy(NetworkPolicy):
    @property
    def enabled(self):return True
    def status(self):
        return {'enabled':True,'scope':'This source edition permits app loopback requests only. An independently running local model server is outside this process.',
                'endpoint':'http://127.0.0.1:1234','native_note':'No native or cloud helpers are included.'}
    def set_enabled(self,enabled,**kwargs):
        if enabled is not True:raise NetworkRestricted('This source edition is always local-only.')
        return self.status()


class PublicLocalModel(LocalModel):
    """Attach to a manually loaded supported LM Studio instance only.

    No CLI start, model download/load/switch/unload, or closure of an external
    server. A GET status before explicit Connect does not contact LM Studio.
    """
    def __init__(self):
        super().__init__(None,daily=True)
    def status(self):
        if self.selection is None:
            return {'ready':False,'reason':'Local AI is off. Start and load a supported model manually in LM Studio, then select Connect.'}
        state=super().status()
        if not state['ready'] and state.get('reason','').startswith('Click Start local model'):
            state['reason']='Load a supported model manually in LM Studio, then choose Connect.'
        return state
    def prepare(self,target=None,*,replace=None):
        if target is not None or replace is not None:
            raise LocalModelError('Load or switch models manually in LM Studio.')
        if not self.inference.acquire(blocking=False):raise LocalModelError('A local model operation is in progress.')
        try:
            self.model_key='e4b';self.selection=self.models['e4b']
            state=self.status()
            if not state['ready']:self.selection=None;self.model_key=None
            return state
        finally:self.inference.release()
    def unload(self,**kwargs):
        if not self.inference.acquire(blocking=False):raise LocalModelError('Wait for the local suggestion to finish.')
        try:
            self.selection=None;self.model_key=None
            return {'ready':False,'reason':'Local AI disconnected. Your LM Studio model was not changed.'}
        finally:self.inference.release()


class OpeningSession:
    def __init__(self,*,native_capability=None):
        if native_capability is not None and (not isinstance(native_capability,str) or not NATIVE_CAPABILITY.fullmatch(native_capability)):
            raise ValueError('The native launch capability is invalid.')
        self.native=native_capability is not None
        self._code=None if self.native else secrets.token_urlsafe(24)
        self._capability=native_capability
        self._expires=time.monotonic()+OPENING_TTL
        self._lock=Lock()
    def opening_code(self):
        # CLI only, never sent as part of an HTML response.
        with self._lock:return self._code
    def open(self,code):
        if not isinstance(code,str) or not TOKEN.fullmatch(code):return None
        with self._lock:
            if self._code is None or time.monotonic()>self._expires or not hmac.compare_digest(code,self._code):
                return None
            self._code=None;self._capability=secrets.token_urlsafe(32)
            return self._capability
    def authorized(self,header):
        if not isinstance(header,str) or not TOKEN.fullmatch(header):return False
        with self._lock:return self._capability is not None and hmac.compare_digest(header,self._capability)
    def close(self):
        with self._lock:self._code=None;self._capability=None



UNLOCK_PAGE=b"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Open Proseform</title><style>body{background:#191b23;color:#e8e9f0;font:16px system-ui,sans-serif;margin:0;min-height:100vh;display:grid;place-items:center}main{max-width:32rem;padding:2rem}label,input,button{display:block}input{font:inherit;width:100%;box-sizing:border-box;margin:.6rem 0;padding:.6rem}button{font:inherit;padding:.55rem 1rem}p{line-height:1.5}</style><main><h1>Open Proseform</h1><p id="message">Paste the single-use opening code displayed in your terminal. It is valid only for this launch.</p><form method="post" action="/unlock"><label for="code">Opening code</label><input id="code" name="code" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" required><button>Open writing workspace</button></form><p>If the code has already been used or expired, save/close the old session and restart Proseform in your terminal.</p></main><script>(async()=>{try{const cap=sessionStorage.getItem('proseform-public-session');if(!cap)return;const r=await fetch('/app',{headers:{'X-Proseform-Session':cap},cache:'no-store',redirect:'error'});if(!r.ok){sessionStorage.removeItem('proseform-public-session');return;}const html=await r.text();document.open();document.write(html);document.close();}catch(_){document.getElementById('message').textContent='This source edition needs browser tab session storage and a running local server.';}})();</script></html>"""


NATIVE_LOADER=b"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Opening Proseform</title><style>body{background:#191b23;color:#e8e9f0;font:16px system-ui,sans-serif;margin:0;min-height:100vh;display:grid;place-items:center}main{max-width:32rem;padding:2rem}</style><main><h1>Proseform Open</h1><p id="message">Opening your local writing workspace...</p></main><script>(async()=>{try{const cap=sessionStorage.getItem('proseform-public-session');if(!cap)throw new Error();const r=await fetch('/app',{headers:{'X-Proseform-Session':cap},cache:'no-store',redirect:'error'});if(!r.ok)throw new Error();const html=await r.text();document.open();document.write(html);document.close();}catch(_){sessionStorage.removeItem('proseform-public-session');document.getElementById('message').textContent='This workspace opens only inside the Proseform Open Mac app. Close and reopen the app to retry.';}})();</script></html>"""


def accepted_page(capability):
    # HTML is no-store; the token is neither a URL parameter nor a cookie sent
    # automatically to unrelated ports. It exists only in same-origin tab
    # sessionStorage and explicitly authorized fetch headers.
    return ('<!doctype html><meta charset="utf-8"><title>Opening Proseform</title>'
            '<p id="message">Opening Proseform…</p><script>try{sessionStorage.setItem('
            +json.dumps(SESSION_KEY)+','+json.dumps(capability)+
            ');location.replace("/");}catch(_){document.getElementById("message").textContent="Browser tab session storage is required; restart the server to obtain a new opening code.";}</script>').encode('utf-8')


def secure_handler(router,session):
    class SecureHandler(router):
        def gate(self,status,body,kind='text/plain; charset=utf-8',headers=()):
            self.send_response(status)
            self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','same-origin')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; media-src blob:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            for key,value in headers:self.send_header(key,value)
            self.end_headers();self.wfile.write(body)
        def route(self,method):
            url=urlsplit(self.path);host=f'127.0.0.1:{self.server.server_port}';origin='http://'+host
            site=self.headers.get('Sec-Fetch-Site');incoming=self.headers.get('Origin')
            if (self.headers.get('Host')!=host or (incoming is not None and incoming!=origin)
                    or site not in (None,'none','same-origin') or (method=='POST' and incoming!=origin)):
                return self.gate(403,b'Request blocked. Open the exact local Proseform address in your browser.')
            headers=self.headers.get_all(SESSION_HEADER) or []
            authorized=len(headers)==1 and session.authorized(headers[0])
            if session.native and url.path=='/unlock':
                return self.gate(403,b'This edition opens only inside the Proseform Open Mac app.')
            if method=='POST' and url.path=='/unlock' and not url.query and not authorized:
                if self.headers.get_content_type()!='application/x-www-form-urlencoded':
                    return self.gate(415,b'Use the opening form.')
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=1024:raise ValueError
                    data=parse_qs(self.rfile.read(length).decode('ascii'),strict_parsing=True,max_num_fields=1)
                    if set(data)!= {'code'} or len(data['code'])!=1:raise ValueError
                    capability=session.open(data['code'][0])
                except (OSError,ValueError,UnicodeError):capability=None
                if capability is None:return self.gate(403,b'Invalid or expired opening code. Return to the opening page to try again.')
                return self.gate(200,accepted_page(capability),'text/html; charset=utf-8')
            if not authorized:
                if method=='GET' and url.path=='/' and not url.query:
                    return self.gate(200,NATIVE_LOADER if session.native else UNLOCK_PAGE,'text/html; charset=utf-8')
                return self.gate(403,b'Open the Proseform Open Mac app first.' if session.native else b'Open Proseform using its one-time terminal code first.')
            # Real application HTML is fetched explicitly with an exact-origin
            # capability before any story catalog or manuscript is disclosed.
            if url.path=='/unlock':return self.gate(403,b'This browser session is already open.')
            if method=='GET' and url.path=='/app' and not url.query:self.path='/'
            elif method=='GET' and url.path=='/' and not url.query:
                return self.gate(200,NATIVE_LOADER if session.native else UNLOCK_PAGE,'text/html; charset=utf-8')
            return super().route(method)
    return SecureHandler


class PublicServer(ThreadingHTTPServer):
    # Wait for in-flight local saves when normal Ctrl+C closes the server.
    daemon_threads=False
    def server_bind(self):
        # HTTPServer.server_bind performs a reverse DNS lookup. This server
        # accepts only the precise IPv4 loopback literal, so bind directly
        # through TCPServer and use the literal server name instead.
        if self.server_address[0]!='127.0.0.1':
            raise ValueError('The public server requires IPv4 loopback.')
        TCPServer.server_bind(self)
        self.server_name,self.server_port=self.server_address[:2]
    def handle_error(self,request,client_address):
        print('A local request could not complete. Retry it in Proseform; no request details were logged.',file=sys.stderr)


class NativeLease:
    """One inherited anonymous read pipe carries the initial capability and
    subsequently the parent's lifetime. No argv/env/token URL or log material.
    """
    def __init__(self,fd,*,timeout=5):
        self.fd=fd;self.dead=Event();self.finished=Event();self.session=None;self.worker=None
        try:
            info=os.fstat(fd)
            flags=fcntl.fcntl(fd,fcntl.F_GETFL)
            if not stat.S_ISFIFO(info.st_mode) or flags&os.O_ACCMODE!=os.O_RDONLY:
                raise ValueError('Native launch requires its inherited read pipe.')
            # Read exactly the fixed ASCII frame, bounded size and time.
            expected=len(NATIVE_FRAME)+43+1
            frame=bytearray();until=time.monotonic()+timeout
            while len(frame)<expected:
                remaining=until-time.monotonic()
                if remaining<=0 or not select.select([fd],[],[],remaining)[0]:
                    raise ValueError('Native launch did not provide its complete lease.')
                chunk=os.read(fd,expected-len(frame))
                if not chunk:raise ValueError('Native launch parent closed its lease.')
                frame.extend(chunk)
            if not frame.startswith(NATIVE_FRAME) or frame[-1:]!=b'\n':
                raise ValueError('The native launch lease is invalid.')
            capability=bytes(frame[len(NATIVE_FRAME):-1]).decode('ascii')
            if not NATIVE_CAPABILITY.fullmatch(capability):
                raise ValueError('The native launch capability is invalid.')
            # Readability at this boundary means EOF or an unexpected extra
            # byte: the parent protocol is exactly one frame, then silence.
            if select.select([fd],[],[],0)[0]:
                raise ValueError('Native launch lease is no longer valid.')
            self.session=OpeningSession(native_capability=capability)
        except (OSError,ValueError,UnicodeError,TypeError):
            self.close()
            raise ValueError('The native launch lease is unavailable or invalid.') from None

    def start(self):
        def watch():
            try:
                while not self.finished.is_set():
                    if select.select([self.fd],[],[],0.15)[0]:
                        # EOF or any unexpected further byte revokes admission.
                        os.read(self.fd,1)
                        self.dead.set();self.session.close();return
            except (OSError,ValueError):
                self.dead.set();self.session.close()
        self.worker=Thread(target=watch,name='Proseform parent lease',daemon=True);self.worker.start()

    def require_alive(self):
        if self.dead.is_set() or select.select([self.fd],[],[],0)[0]:
            self.dead.set();self.session.close()
            raise ValueError('The native launch parent is no longer available.')

    def close(self):
        self.finished.set()
        if self.session:self.session.close()
        if self.worker:self.worker.join(timeout=1)
        if self.fd is not None:
            try:os.close(self.fd)
            except OSError:pass
            self.fd=None


def validate_native_edition():
    """Only the packaged native backend accepts the parent descriptor."""
    if not getattr(sys,'frozen',False) or not getattr(sys,'_MEIPASS',None):
        raise ValueError('Native mode requires the packaged Mac beta.')
    path=Path(sys._MEIPASS)/NATIVE_MANIFEST
    if path.is_symlink() or not path.is_file() or path.stat().st_size>1024:
        raise ValueError('The packaged native edition marker is missing.')
    marker=json.loads(path.read_text())
    if (not isinstance(marker,dict) or set(marker)!={'format','edition'}
            or type(marker['format']) is not int or marker['format']!=1 or marker['edition']!=NATIVE_EDITION):
        raise ValueError('The packaged native edition marker is invalid.')


def run_native(fd,*,expected_root=None,port=NATIVE_PORT,seed=None,ready=None):
    """Internal native entrypoint; root/port/seed overrides exist only for tests.

    main() authenticates the packaged edition and accepts descriptor zero only.
    The sole actual root/port pair is the independent Mac beta profile.
    """
    lease=NativeLease(fd);policy=None;server=None
    try:
        lease.start();lease.require_alive()
        # Reserve the exact loopback port before creating any profile or
        # recovering a pending merge. Do not handle requests until the
        # workspace and capability gate are fully initialized.
        server=PublicServer(('127.0.0.1',port),None)
        lease.require_alive()
        root=prepare_profile(public_home(native=True) if expected_root is None else expected_root,
                             expected=expected_root,native=True)
        lease.require_alive()
        with LibraryLock(root/'Library'):
            stories=initialize_stories(root,seed=seed);lease.require_alive()
            policy=PublicPolicy(root/'Library');model=PublicLocalModel()
            router=project_handler(stories,model,root,public_policy=policy)
            server.RequestHandlerClass=secure_handler(router,lease.session);server.timeout=.15
            lease.require_alive()
            profile=json.loads((root/MARKER).read_text())['id']
            line=f'PROSEFORM_READY http://127.0.0.1:{server.server_port}/ {profile}'
            if ready is None:print(line,flush=True)
            else:ready(line)
            try:
                # Watcher revokes admission immediately; bounded wait allows
                # normal return without cross-thread shutdown deadlocks.
                while not lease.dead.is_set():server.handle_request()
            except KeyboardInterrupt:pass
            finally:
                lease.session.close();server.server_close();server=None
            try:router.close_backups()
            finally:router.archive_projects()
        return 0
    finally:
        lease.close()
        if server is not None:server.server_close()
        if policy:policy.close()



def main():
    parser=argparse.ArgumentParser(description='Start the local-only Proseform V2 browser source beta.')
    parser.add_argument('--native-parent-fd',type=int,help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.native_parent_fd is not None or getattr(sys,'frozen',False):
        # No fallback to browser mode from a native backend, no arbitrary
        # descriptor/profile/port, and no external path or secrets printed.
        try:
            if args.native_parent_fd!=0:raise ValueError('Native launch requires descriptor zero.')
            validate_native_edition()
            return run_native(0)
        except (OSError,ValueError,RuntimeError):
            print('Proseform Open could not start or finish its local recovery archive. Existing data was preserved.',file=sys.stderr)
            return 1
    # The single-use code is displayed in the local terminal, not a redirected
    # stream/log. Do not persist it or include it in a browser URL.
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error('Run Proseform interactively in a terminal; do not redirect the opening code.')
    try:
        root=prepare_profile(public_home())
        with LibraryLock(root/'Library'):
            stories=initialize_stories(root)
            policy=PublicPolicy(root/'Library');model=PublicLocalModel();session=OpeningSession()
            try:
                router=project_handler(stories,model,root,public_policy=policy)
                with PublicServer(('127.0.0.1',PUBLIC_PORT),secure_handler(router,session)) as server:
                    print(f'Open http://127.0.0.1:{PUBLIC_PORT}/ in your local browser.')
                    print('Single-use opening code (expires in 10 minutes): '+session.opening_code(),flush=True)
                    print('Leave this terminal running. Press Ctrl+C after saving to stop.',flush=True)
                    try:server.serve_forever()
                    except KeyboardInterrupt:pass
                try:router.close_backups()
                finally:router.archive_projects()
                print('Proseform stopped. Local recovery archives are in the public profile.')
            finally:session.close();policy.close()
    except (OSError,ValueError,RuntimeError):
        print('Proseform could not open or finish its local recovery archive. Existing data was preserved. Check that another Proseform source session is not running and review the separate public profile.',file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
