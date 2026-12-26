"""Public Mac parent-lease and profile boundaries; synthetic files only."""
import http.client
import json
import os
import re
import secrets
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from proseform_projects import Projects
from proseform_public import (NATIVE_EDITION,NATIVE_FRAME,NATIVE_MANIFEST,MARKER,SESSION_HEADER,
                              NativeLease,prepare_profile,run_native,validate_native_edition)
from proseform_store import LibraryLock

SOURCE=Path(__file__).resolve().parents[1]
# Match the native shell's real first-launch deadline (35 seconds). On hosted
# macOS, the durable fixture seed can take longer than ten seconds.
READY_TIMEOUT_SECONDS=35
# Instrument only the synthetic child. The production entrypoint, full demo,
# startup deadline and readiness record remain unchanged.
CHILD=r"""import faulthandler,socket,sys,time
from pathlib import Path
started=time.monotonic()
def mark(name):
    print(f"PF_NATIVE_DIAG child {name} {time.monotonic()-started:.3f}s",file=sys.stderr,flush=True)
def traced(name,fn):
    def call(*args,**kwargs):
        mark(name+".begin")
        try:
            value=fn(*args,**kwargs)
        except BaseException:
            mark(name+".failed")
            raise
        mark(name+".end")
        return value
    return call
mark("import.begin")
faulthandler.dump_traceback_later(15,repeat=True,file=sys.stderr)
try:
    import proseform_public as public
    mark("import.end")
    # Neither native startup nor requests need reverse DNS for a literal bind.
    def reject_reverse_dns(*args,**kwargs):
        raise AssertionError("Unexpected reverse DNS in public native fixture")
    socket.getfqdn=reject_reverse_dns
    public.NativeLease.__init__=traced("lease.frame",public.NativeLease.__init__)
    public.NativeLease.start=traced("lease.watch",public.NativeLease.start)
    public.PublicServer.__init__=traced("port",public.PublicServer.__init__)
    public.prepare_profile=traced("profile",public.prepare_profile)
    public.LibraryLock.__enter__=traced("library.lock",public.LibraryLock.__enter__)
    public.initialize_stories=traced("stories",public.initialize_stories)
    public.project_handler=traced("router",public.project_handler)
    def full_seed(store):
        from proseform_demo import seed_demo
        return traced("seed.full",seed_demo)(store)
    def tiny_seed(store):
        first=store.list()[0]["id"]
        store.save(first,"Fictional diagnostic","Synthetic diagnostic text only.",0)
        return first
    def ready(line):
        mark("ready.emit")
        print(line,flush=True)
        mark("ready.sent")
        faulthandler.cancel_dump_traceback_later()
    seed=full_seed if len(sys.argv)==2 else traced("seed.tiny",tiny_seed)
    mark("run.begin")
    raise SystemExit(public.run_native(0,expected_root=Path(sys.argv[1]),port=0,seed=seed,ready=ready))
finally:
    faulthandler.cancel_dump_traceback_later()
"""
PARENT=r"""import subprocess,sys,time
started=time.monotonic()
def mark(name):
    print(f"PF_NATIVE_DIAG parent {name} {time.monotonic()-started:.3f}s",file=sys.stderr,flush=True)
mark("spawn.begin")
# Inherit the test's temporary diagnostic file instead of suppressing the
# grandchild's stderr or creating an undrained pipe.
child=subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,close_fds=True)
mark("spawn.end")
child.stdin.write(('PFPUBLIC1 '+sys.stdin.readline().strip()+'\n').encode());child.stdin.flush()
mark("lease.sent")
line=child.stdout.readline().decode().strip()
mark("ready.received")
print(line,flush=True);print(child.pid,flush=True)
mark("ready.forwarded")
while True:time.sleep(1)
"""


def sanitized_diagnostics(handle):
    """Only fixed stage names and stack frame basename/line/function escape
    the private temporary stderr; never echo raw exception text, locals,
    profile paths, tokens, story IDs, environment or arbitrary output."""
    raw=os.pread(handle.fileno(),65536,0).decode("utf-8",errors="replace")
    safe=[]
    for line in raw.splitlines():
        if re.fullmatch(r"PF_NATIVE_DIAG (?:child|parent) [a-z.]+ \d+\.\d{3}s",line):
            safe.append(line)
        elif re.fullmatch(r"Timeout \(0:00:15\)!",line):
            safe.append("PF_NATIVE_DIAG traceback timer")
        else:
            frame=re.fullmatch(r'\s*File "([^"]+)", line (\d+) in ([A-Za-z_<>.]+)',line)
            if frame:
                basename=Path(frame[1]).name
                if re.fullmatch(r"[A-Za-z0-9_.<>-]{1,100}",basename):
                    safe.append(f"  {basename}:{frame[2]} {frame[3]}")
    return "\n".join(safe[-100:]) or "PF_NATIVE_DIAG no recognized stage or stack records"



def readiness_line(process):
    deadline=time.monotonic()+READY_TIMEOUT_SECONDS
    record=bytearray()
    fd=process.stdout.fileno()
    while len(record)<256:
        remaining=deadline-time.monotonic()
        if remaining<=0 or not select.select([fd],[],[],remaining)[0]:
            return None,"timeout"
        byte=os.read(fd,1)
        if not byte:return None,"eof"
        record.extend(byte)
        if byte==b"\n":return record.decode("ascii",errors="replace").strip(),"line"
    return None,"overlong"


class NativeRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='pf-public-native-');self.addCleanup(temp.cleanup)
        self.temp=Path(temp.name).resolve()
        self.root=self.temp/'native'

    @staticmethod
    def token():return secrets.token_urlsafe(32)

    _diagnostic_probe_ran=False

    def diagnostic_file(self):
        handle=tempfile.TemporaryFile(mode="w+b",dir=self.temp)
        self.addCleanup(handle.close)
        return handle

    def start(self,root=None):
        root=self.root if root is None else root
        diagnostic=self.diagnostic_file()
        child=subprocess.Popen([sys.executable,'-c',CHILD,str(root)],cwd=SOURCE,
                               stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=diagnostic,
                               close_fds=True,start_new_session=True)
        self.addCleanup(self.terminate,child)
        token=self.token();child.stdin.write(NATIVE_FRAME+token.encode()+b'\n');child.stdin.flush()
        port,ident=self.read_ready(child,diagnostic)
        return child,token,port,ident

    def read_ready(self,process,diagnostic,*,group=False):
        started=time.monotonic()
        line,outcome=readiness_line(process)
        if line is None:
            status=process.poll()
            print(sanitized_diagnostics(diagnostic),flush=True)
            # Finish only the exact failed isolated fixture before the tiny
            # comparison, so diagnostics do not compete with the hung child.
            self.terminate(process,group=group)
            if outcome=="timeout":
                try:self.probe_tiny_once()
                except (OSError,ValueError,subprocess.SubprocessError):
                    print("PF_NATIVE_DIAG tiny probe unavailable",flush=True)
            self.fail(f'No complete native readiness record ({outcome}, deadline={READY_TIMEOUT_SECONDS}s, exit={status})')
        print(f'Native fixture readiness: {time.monotonic()-started:.2f}s',flush=True)
        match=re.fullmatch(r'PROSEFORM_READY http://127\.0\.0\.1:(\d+)/ ([0-9a-f]{32})',line)
        if match is None:print(sanitized_diagnostics(diagnostic),flush=True)
        self.assertIsNotNone(match,'Missing native readiness record')
        return int(match.group(1)),match.group(2)

    def probe_tiny_once(self):
        # A separate diagnostic after an already failing full-startup test;
        # never substitutes for it, changes its timeout or masks failure.
        if type(self)._diagnostic_probe_ran:return
        type(self)._diagnostic_probe_ran=True
        diagnostic=self.diagnostic_file()
        child=subprocess.Popen([sys.executable,'-c',CHILD,str(self.temp/'tiny-diagnostic'),'tiny'],
                               cwd=SOURCE,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                               stderr=diagnostic,close_fds=True,start_new_session=True)
        started=time.monotonic()
        try:
            child.stdin.write(NATIVE_FRAME+self.token().encode()+b'\n');child.stdin.flush()
            line,outcome=readiness_line(child)
            ready=line is not None and bool(re.fullmatch(r'PROSEFORM_READY http://127\.0\.0\.1:(\d+)/ ([0-9a-f]{32})',line))
            print(f"PF_NATIVE_DIAG tiny readiness={ready} outcome={outcome} elapsed={time.monotonic()-started:.3f}s",flush=True)
        except (OSError,ValueError):
            print("PF_NATIVE_DIAG tiny probe error",flush=True)
        finally:
            print(sanitized_diagnostics(diagnostic),flush=True)
            self.terminate(child)

    @staticmethod
    def terminate(child,*,group=False):
        if getattr(child,"_pf_terminated",False):return
        if child.poll() is None:
            if child.stdin and not child.stdin.closed:child.stdin.close()
            try:child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill();child.wait(timeout=3)
        if group:
            # The parent-death simulation owns a dedicated session. If its
            # readiness failed before the child PID was forwarded, the
            # grandchild must not remain as an orphan fixture.
            try:os.killpg(child.pid,signal.SIGKILL)
            except ProcessLookupError:pass
        for stream in (child.stdin,child.stdout,child.stderr):
            if stream and not stream.closed:stream.close()
        child._pf_terminated=True

    def request(self,port,method,path,body=None,*,cap=None,story=None,headers=None):
        connection=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
        fields={'Origin':f'http://127.0.0.1:{port}'} if method=='POST' else {}
        if cap:fields[SESSION_HEADER]=cap
        if story:fields['X-Astra-Story']=story
        if body is not None:fields['Content-Type']='application/json';body=json.dumps(body)
        fields.update(headers or {})
        try:
            connection.request(method,path,body,fields)
            r=connection.getresponse();return r.status,r.read(),dict(r.getheaders())
        finally:connection.close()

    def archive_check(self,root,story,draft,text):
        files=list((root/'Backups'/story).glob('*.zip'))
        self.assertTrue(files)
        found=False
        for file in files:
            with zipfile.ZipFile(file) as archive:
                self.assertIsNone(archive.testzip())
                name='data/drafts/'+draft+'.json'
                if name in archive.namelist() and json.loads(archive.read(name))['text']==text:found=True
        self.assertTrue(found,'No completed archive includes the final saved draft')

    def test_native_pipe_session_no_opening_form_separate_profile_and_relaunch(self):
        child,token,port,ident=self.start()
        p=Projects(self.root/'Library/Stories',strict=True)
        first,other=p.catalog;story=first['id'];draft=first['first']
        status,body,headers=self.request(port,'GET','/')
        self.assertEqual(status,200);self.assertNotIn(b'<form',body);self.assertNotIn(token.encode(),body)
        self.assertNotIn(story.encode(),body);self.assertEqual(headers['Cache-Control'],'no-store')
        for cap in (None,token):
            self.assertEqual(self.request(port,'POST','/unlock',{'code':'not-available'},cap=cap)[0],403)
        for uri in ('/app','/api/stories','/api/drafts','/api/drafts/'+draft):
            self.assertEqual(self.request(port,'GET',uri,story=story)[0],403)
        self.assertEqual(self.request(port,'GET','/app',cap=token,headers={'Host':'bad.invalid'})[0],403)
        self.assertEqual(self.request(port,'GET','/api/drafts',cap=token,story=story,headers={'Origin':'https://example.invalid'})[0],403)
        status,html,_=self.request(port,'GET','/app',cap=token);self.assertEqual(status,200)
        self.assertIn(story.encode(),html);self.assertNotIn(token.encode(),html)
        self.assertEqual(self.request(port,'GET','/api/drafts/'+draft,cap=token,story=other['id'])[0],400)
        body={'title':'Fictional native draft','text':'Fictional local saved body.','revision':0}
        self.assertEqual(self.request(port,'POST','/api/drafts/'+draft+'/save',body,cap=token,story=story)[0],200)
        child.stdin.close();self.assertEqual(child.wait(timeout=10),0)
        self.archive_check(self.root,story,draft,body['text'])
        self.assertTrue(list((self.root/'Backups'/other['id']).glob('*.zip')))
        marker=json.loads((self.root/MARKER).read_text());self.assertEqual(marker['edition'],NATIVE_EDITION);self.assertEqual(marker['id'],ident)
        with self.assertRaises(ValueError):prepare_profile(self.root,expected=self.root,native=False)
        next_child,next_token,next_port,next_ident=self.start()
        self.assertEqual(next_ident,ident);self.assertNotEqual(next_token,token)
        self.assertEqual(self.request(next_port,'GET','/api/drafts/'+draft,cap=token,story=story)[0],403)
        status,data,_=self.request(next_port,'GET','/api/drafts/'+draft,cap=next_token,story=story)
        self.assertEqual(status,200);self.assertEqual(json.loads(data)['text'],body['text'])
        next_child.stdin.close();self.assertEqual(next_child.wait(timeout=10),0)

    def test_malformed_lease_and_port_collision_refuse_before_profile(self):
        for frame,close_parent in [(b'',True),(b'PFPUBLIC1 short\n',True),(NATIVE_FRAME+b'x'*43+b'!',False),
            (NATIVE_FRAME+self.token().encode()+b'\nextra',False),
            (NATIVE_FRAME+self.token().encode()+b'\n',True)]:
            reader,writer=os.pipe()
            try:
                if frame:os.write(writer,frame)
                if close_parent:os.close(writer);writer=None
                with self.assertRaises(ValueError):run_native(reader,expected_root=self.root,port=0)
                self.assertFalse(self.root.exists())
            finally:
                if writer is not None:os.close(writer)
        fd=os.open('/dev/null',os.O_RDONLY)
        with self.assertRaises(ValueError):run_native(fd,expected_root=self.root,port=0)
        self.assertFalse(self.root.exists())
        with socket.socket() as busy:
            busy.bind(('127.0.0.1',0));busy.listen()
            reader,writer=os.pipe()
            try:
                os.write(writer,NATIVE_FRAME+self.token().encode()+b'\n')
                with self.assertRaises(OSError):run_native(reader,expected_root=self.root,port=busy.getsockname()[1])
                self.assertFalse(self.root.exists())
            finally:os.close(writer)

    def test_bad_manifest_and_source_cli_fail_closed(self):
        self.assertIn('source beta',subprocess.check_output([sys.executable,str(SOURCE/'proseform_public.py'),'--help'],text=True))
        # Source invocation must refuse the internal native flag before opening any profile.
        result=subprocess.run([sys.executable,str(SOURCE/'proseform_public.py'),'--native-parent-fd','0'],
                              input=b'invalid',capture_output=True)
        self.assertNotEqual(result.returncode,0);self.assertNotIn(b'READY',result.stdout)
        bundle=self.temp/'extracted-package';bundle.mkdir()
        with patch.object(sys,'frozen',True,create=True),patch.object(sys,'_MEIPASS',str(bundle),create=True):
            with self.assertRaises(ValueError):validate_native_edition()
            manifest=bundle/NATIVE_MANIFEST
            manifest.write_text(json.dumps({'format':True,'edition':NATIVE_EDITION}))
            with self.assertRaises(ValueError):validate_native_edition()
            manifest.write_text(json.dumps({'format':1,'edition':NATIVE_EDITION,'unexpected':True}))
            with self.assertRaises(ValueError):validate_native_edition()
            manifest.write_text(json.dumps({'format':1,'edition':NATIVE_EDITION}))
            validate_native_edition()

    def test_extra_lease_data_revokes_session_and_closes_server(self):
        child,token,port,_=self.start()
        p=Projects(self.root/'Library/Stories',strict=True);story=p.catalog[0]['id']
        self.assertEqual(self.request(port,'GET','/api/drafts',cap=token,story=story)[0],200)
        child.stdin.write(b'!');child.stdin.flush()
        self.assertEqual(child.wait(timeout=10),0)
        with self.assertRaises(OSError):self.request(port,'GET','/api/drafts',cap=token,story=story)

    def test_parent_death_releases_port_and_library_lock_with_archive(self):
        token=self.token()
        diagnostic=self.diagnostic_file()
        parent=subprocess.Popen([sys.executable,'-c',PARENT,CHILD,str(self.root)],cwd=SOURCE,
                                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=diagnostic,
                                close_fds=True,start_new_session=True)
        parent.stdin.write((token+'\n').encode());parent.stdin.flush()
        self.addCleanup(self.terminate,parent,group=True)
        port,_=self.read_ready(parent,diagnostic,group=True);pid=int(parent.stdout.readline())
        p=Projects(self.root/'Library/Stories',strict=True);story=p.catalog[0]['id'];draft=p.catalog[0]['first']
        body={'title':'Before parent death','text':'Recoverable fictional sentence.','revision':0}
        self.assertEqual(self.request(port,'POST','/api/drafts/'+draft+'/save',body,cap=token,story=story)[0],200)
        parent.kill();parent.wait(timeout=4)
        # A process-only kill must close the parent's writer even while the
        # backend child remains alive. Wait for archive and lock release.
        until=time.monotonic()+10;closed=False
        while time.monotonic()<until:
            try:
                with LibraryLock(self.root/'Library'):pass
                closed=True;break
            except RuntimeError:time.sleep(.05)
        if not closed:
            try:os.kill(pid,signal.SIGKILL)
            except ProcessLookupError:pass
        self.assertTrue(closed,'Backend did not release its library after parent death')
        with self.assertRaises(OSError):self.request(port,'GET','/api/drafts',cap=token,story=story)
        self.archive_check(self.root,story,draft,body['text'])

if __name__=='__main__':unittest.main()
