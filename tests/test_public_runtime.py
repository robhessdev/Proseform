"""Public local-only runtime gates against synthetic profiles and mocked model."""
import http.client
import json
import re
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import patch

from proseform_public import (PublicPolicy, PublicLocalModel, OpeningSession, PublicServer, secure_handler,
                              prepare_profile, initialize_stories, MARKER, SESSION_HEADER)
from proseform_projects import Projects, project_handler
from proseform_store import LibraryLock


def seed(store):
    first=store.list()[0]['id']
    store.save(first,'Fictional demo','Fictional demo text only.',0)
    return first


class PublicRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix='pf-public-runtime-fixture-');self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()/'public'
        prepare_profile(self.root,expected=self.root)
        with LibraryLock(self.root/'Library'):
            self.books=initialize_stories(self.root,seed=seed)
        self.p=Projects(self.books,strict=True);self.a=self.p.catalog[0]['id'];self.b=self.p.catalog[1]['id']
        self.doc=self.p.stores[self.a].create('Synthetic test draft')
        self.p.stores[self.a].save(self.doc['id'],self.doc['title'],'SYNTHETIC PRIVATE FIXTURE TEXT',0)

    def server(self):
        policy=PublicPolicy(self.root/'Library');model=PublicLocalModel();session=OpeningSession()
        router=project_handler(self.books,model,self.root,public_policy=policy)
        server=PublicServer(('127.0.0.1',0),secure_handler(router,session))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def close():
            server.shutdown();server.server_close();thread.join();router.close_backups()
            session.close();policy.close()
        self.addCleanup(close)
        origin=f'http://127.0.0.1:{server.server_port}'
        def call(method,path,body=None,*,story=None,cap=None,headers=None):
            c=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            fields={'Origin':origin} if method=='POST' else {}
            if cap:fields[SESSION_HEADER]=cap
            if story:fields['X-Astra-Story']=story
            if body is not None:
                if isinstance(body,dict) and path!='/unlock':body=json.dumps(body);fields['Content-Type']='application/json'
                elif isinstance(body,dict):body=urlencode(body);fields['Content-Type']='application/x-www-form-urlencoded'
            fields.update(headers or {})
            try:
                c.request(method,path,body,fields);r=c.getresponse();return r.status,r.read(),dict(r.getheaders())
            finally:c.close()
        def authorize():
            code=session.opening_code();status,body,headers=call('POST','/unlock',{'code':code})
            self.assertEqual(status,200)
            self.assertEqual(headers['Cache-Control'],'no-store')
            self.assertNotIn('Set-Cookie',headers);self.assertNotIn(code.encode(),body)
            match=re.search(rb'sessionStorage.setItem\("proseform-public-session","([A-Za-z0-9_-]+)"\)',body)
            self.assertIsNotNone(match)
            return match[1].decode()
        return model,session,call,authorize,router

    def test_literal_loopback_bind_needs_no_reverse_dns_and_keeps_opening_gate(self):
        with patch('socket.getfqdn',side_effect=AssertionError('Unexpected reverse DNS')) as lookup:
            with PublicServer(('127.0.0.1',0),None) as bound:
                self.assertEqual(bound.server_address,('127.0.0.1',bound.server_port))
                self.assertEqual(bound.socket.getsockname(),bound.server_address)
                self.assertEqual(bound.server_name,'127.0.0.1')
                self.assertGreater(bound.server_port,0)
            _,_,call,authorize,_=self.server()
            self.assertEqual(call('GET','/')[0],200)
            self.assertEqual(call('GET','/api/drafts',story=self.a)[0],403)
            cap=authorize()
            self.assertEqual(call('GET','/app',cap=cap,headers={'Host':'localhost'})[0],403)
            self.assertEqual(call('GET','/api/drafts/'+self.doc['id'],story=self.b,cap=cap)[0],400)
            status,data,_=call('GET','/api/drafts/'+self.doc['id'],story=self.a,cap=cap)
            self.assertEqual(status,200)
            self.assertEqual(json.loads(data)['text'],'SYNTHETIC PRIVATE FIXTURE TEXT')
            lookup.assert_not_called()

    def test_literal_loopback_bind_rejects_other_addresses_before_socket_bind(self):
        for host in ('','localhost','0.0.0.0','127.0.0.2','::1','192.0.2.1'):
            with self.subTest(host=host):
                with patch('socketserver.TCPServer.server_bind') as bind:
                    with self.assertRaises(ValueError):
                        PublicServer((host,0),None)
                    bind.assert_not_called()

    def test_one_time_origin_bound_open_and_every_sensitive_route_requires_capability(self):
        model,session,call,authorize,_=self.server()
        code=session.opening_code()
        status,body,_=call('GET','/')
        self.assertEqual(status,200);self.assertNotIn(self.a.encode(),body);self.assertNotIn(code.encode(),body)
        for path in ('/app','/proseform','/write4d','/api/stories','/api/drafts','/api/drafts/'+self.doc['id']):
            self.assertEqual(call('GET',path,story=self.a)[0],403)
        self.assertEqual(call('POST','/api/drafts/'+self.doc['id']+'/save',
                            {'title':'Attempt','text':'Attempt','revision':1},story=self.a)[0],403)
        self.assertEqual(call('POST','/unlock',{'code':code},headers={'Origin':'https://example.invalid'})[0],403)
        self.assertEqual(call('POST','/unlock',{'code':code},headers={'Host':'evil.invalid'})[0],403)
        self.assertEqual(call('POST','/unlock?code=ignored',{'code':code})[0],403)
        self.assertEqual(call('POST','/unlock',{'code':'invalid'})[0],403)
        cap=authorize()
        self.assertNotEqual(cap,code);self.assertIsNone(session.opening_code())
        self.assertEqual(call('POST','/unlock',{'code':code})[0],403)
        self.assertEqual(call('GET','/app',headers={'Cookie':'proseform-public-session='+cap})[0],403)
        self.assertEqual(call('GET','/app',cap=cap,headers={'Sec-Fetch-Site':'cross-site'})[0],403)
        self.assertEqual(call('GET','/app',cap=cap,headers={'Origin':'https://example.invalid'})[0],403)
        status,html,headers=call('GET','/app',cap=cap)
        self.assertEqual(status,200);self.assertIn(self.a.encode(),html);self.assertIn(b'X-Proseform-Session',html)
        self.assertNotIn(cap.encode(),html);self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertEqual(call('GET','/app',cap=cap)[0],200)  # browser reload fetch
        state=json.loads(call('GET','/api/drafts/'+self.doc['id'],story=self.a,cap=cap)[1])
        self.assertEqual(state['text'],'SYNTHETIC PRIVATE FIXTURE TEXT')
        self.assertEqual(call('GET','/api/drafts/'+self.doc['id'],story=self.b,cap=cap)[0],400)
        self.assertEqual(call('POST','/api/drafts/'+self.doc['id']+'/save',{'title':'Changed','text':'Attempt','revision':1},
                            story=self.a,cap=cap,headers={'Origin':'https://example.invalid'})[0],403)
        self.assertEqual(self.p.stores[self.a].load(self.doc['id'])['text'],'SYNTHETIC PRIVATE FIXTURE TEXT')
        session.close();self.assertEqual(call('GET','/api/drafts',story=self.a,cap=cap)[0],403)

    def test_public_core_story_save_word_export_backup_restart(self):
        _,_,call,authorize,router=self.server();cap=authorize()
        def get(path,story=self.a):return call('GET',path,story=story,cap=cap)
        def post(path,data,story=self.a):return call('POST',path,data,story=story,cap=cap)
        d=json.loads(post('/api/drafts',{'title':'Fictional Chapter'})[1])
        result=post('/api/drafts/'+d['id']+'/save',{'title':d['title'],'text':'A fictional chapter.','revision':0})
        self.assertEqual(result[0],200)
        self.assertEqual(post('/api/drafts/'+d['id']+'/save',{'title':d['title'],'text':'Stale','revision':0})[0],409)
        self.assertEqual(get('/api/drafts/'+d['id'],self.b)[0],400)
        status,data,_=post('/api/export',{'id':d['id'],'revision':1,'layout':'document'})
        self.assertEqual(status,200)
        import io
        with zipfile.ZipFile(io.BytesIO(data)) as z:self.assertIn(b'A fictional chapter.',z.read('word/document.xml'))
        status,data,_=post('/api/library-backup',{'destination':'mac'})
        self.assertEqual(status,200);archive=self.root/'Backups'/self.a/json.loads(data)['name']
        with zipfile.ZipFile(archive) as z:self.assertIn(('data/drafts/'+d['id']+'.json'),z.namelist())
        router.archive_projects()
        self.assertTrue(list((self.root/'Backups'/self.b).glob('*.zip')))
        reopened=Projects(self.books,strict=True)
        self.assertEqual(reopened.stores[self.a].load(d['id'])['text'],'A fictional chapter.')
        self.assertEqual(reopened.stores[self.b].load(self.p.catalog[1]['first'])['text'],'Fictional demo text only.')

    def test_external_features_fail_closed_and_optional_local_does_not_touch_models(self):
        model,_,call,authorize,_=self.server();cap=authorize()
        def get(path):return call('GET',path,story=self.a,cap=cap)
        def post(path,data):return call('POST',path,data,story=self.a,cap=cap)
        with patch.object(model,'_request',side_effect=AssertionError('unstaged model access')):
            self.assertFalse(json.loads(get('/api/local-ai')[1])['ready'])
            self.assertTrue(json.loads(get('/api/network-policy')[1])['enabled'])
            self.assertEqual(post('/api/network-policy',{'enabled':False,'confirm_exit':True})[0],403)
            for path,data in [('/api/gemini',{'resume':True}),('/api/drive-mirror',{'enabled':True}),
                ('/api/vision/generate',{}),('/api/backup-drive',{}),('/api/drive-copy',{}),('/api/export-drive',{}),
                ('/api/library-backup',{'destination':'drive'}),('/api/library-backup',{'automatic':True}),
                ('/api/finder',{}),('/api/assign',{}),('/api/trash/empty',{})]:
                self.assertEqual(post(path,data)[0],403,path)
            self.assertEqual(get('/api/gemini')[0],403)
            self.assertFalse(json.loads(get('/api/drive-mirror')[1])['available'])
            self.assertTrue(json.loads(get('/api/vision/image-providers')[1])['restricted'])
            self.assertEqual(post('/api/writing',{'provider':'gemini','cloud_consent':True})[0],403)
            self.assertEqual(post('/api/writing',{'provider':'local','draft_id':self.p.catalog[1]['first']})[0],400)
            self.assertEqual(post('/api/local-ai',{'action':'switch','model':'anything'})[0],400)
            self.assertEqual(post('/api/local-ai',{'action':'stop'})[0],200)
        calls=[]
        def fake(path,*args,**kwargs):
            calls.append(path)
            if path=='/api/v1/models':
                return {'models':[{'key':'gemma4-e4b','loaded_instances':[{'id':'fictional-instance','config':{'context_length':4096}}]}]}
            if path=='/v1/models':return {'data':[{'id':'fictional-instance'}]}
            raise AssertionError(path)
        with patch.object(model,'_request',side_effect=fake):
            self.assertTrue(json.loads(post('/api/local-ai',{'action':'start'})[1])['ready'])
            self.assertEqual(calls,['/api/v1/models','/v1/models'])
            self.assertTrue(json.loads(get('/api/local-ai')[1])['ready'])
            prior=list(calls)
            self.assertFalse(json.loads(post('/api/local-ai',{'action':'stop'})[1])['ready'])
            self.assertFalse(json.loads(get('/api/local-ai')[1])['ready'])
            self.assertEqual(calls,prior) # no external model unload/status after disconnect

    def test_separate_profile_and_no_implicit_adoption_or_reseed(self):
        before=(self.books/'catalog.json').read_bytes()
        self.assertEqual(prepare_profile(self.root,expected=self.root),self.root)
        with LibraryLock(self.root/'Library'):
            self.assertEqual(initialize_stories(self.root,seed=lambda _:self.fail('reseeded')),self.books)
        self.assertEqual((self.books/'catalog.json').read_bytes(),before)
        other=self.root.parent/'existing';other.mkdir(mode=0o700);sentinel=other/'fictional-unrelated';sentinel.write_text('keep')
        with self.assertRaises(ValueError):prepare_profile(other,expected=other)
        self.assertEqual(list(other.iterdir()),[sentinel])
        marker=self.root/MARKER;saved=marker.read_text();loaded=json.loads(saved);loaded['edition']='workspace';marker.write_text(json.dumps(loaded))
        with self.assertRaises(ValueError):prepare_profile(self.root,expected=self.root)
        self.assertEqual(marker.read_text(),json.dumps(loaded));marker.write_text(saved)
        link=self.root.parent/'alias';link.symlink_to(self.root,target_is_directory=True)
        with self.assertRaises(ValueError):prepare_profile(link,expected=link)

    def test_launch_tokens_differ_and_expired_or_old_token_not_admitted(self):
        s1=OpeningSession();s2=OpeningSession();first=s1.open(s1.opening_code())
        self.assertIsNotNone(first);self.assertFalse(s2.authorized(first))
        with patch('proseform_public.time.monotonic',return_value=s2._expires+1):
            self.assertIsNone(s2.open(s2.opening_code()))
        self.assertTrue(s1.authorized(first));s1.close();self.assertFalse(s1.authorized(first))

if __name__=='__main__':unittest.main()
