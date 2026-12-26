'use strict';
// Offline actual-source race regression: node tests/public_save_safety.cjs
// Optional path argument runs the same checks against another HTML revision.
const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=readFileSync(process.argv[2]||resolve(__dirname,'../proseform.html'),'utf8');
function cut(a,b){const start=source.indexOf(a),end=source.indexOf(b,start+1);assert(start>=0&&end>start,[a,b]);return source.slice(start,end);}
const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};};
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function harness(){
  const elements=new Map(),flashes=[],loads=[],routes=[],buffered=[];
  function element(id=''){
    return {id,open:false,hidden:false,disabled:false,value:'',children:[],textContent:'',
      listeners:{},addEventListener(type,fn){(this.listeners[type]??=[]).push(fn);},
      replaceChildren(...nodes){this.children=nodes;},append(...nodes){this.children.push(...nodes);},
      close(){this.open=false;(this.listeners.close||[]).forEach(fn=>fn());},showModal(){this.open=true;},
      setAttribute(){},querySelector(){return element();},focus(){}};
  }
  const by=id=>{if(!elements.has(id))elements.set(id,element(id));return elements.get(id);};
  const doc=(id,text=id+' text',revision=1)=>({id,title:id,text,revision,updated:1,local_only:true});
  const c=vm.createContext({console,by,flashes,loads,routes,buffered,doc,activeStory:{id:'story-A'},
    draft:doc('A'),dirty:false,conflict:false,saving:null,saveTimer:null,
    titleInput:{value:'A'},editor:{contentEditable:'true'},editorText:'A text',
    readEditor:()=>({text:c.editorText}),clearTimeout(){},setTimeout(){},
    bufferEdits(){buffered.push({id:c.draft?.id,text:c.editorText,title:c.titleInput.value});return true;},
    setSaveState(){},stripStatus:{textContent:''},flash:x=>flashes.push(String(x)),
    save:async()=>{c.dirty=false;return !c.conflict;},refreshList:async()=>[],
    apiJSON:async(path,body)=>{routes.push({path,body});return doc(path.split('/').at(-1));},
    renderTabs(){},updateMergeCue(){},renderMergePreview(){c.previews.push(c.run('mergeDocuments.map(d=>d.id).join(",")'));},
    selectMergePosition(){},previews:[],openTabs:['A','B','C'],titles:{},
    document:{createTextNode:text=>({textContent:text}),createElement:()=>element(),documentElement:{inert:false}},
    window:{__PROSEFORM_NATIVE__:true,dispatchEvent(){}},Event:class{},publicSourceMode:true,
    noteDialog:by('note'),historyEventDialog:by('history'),reference:by('reference'),
    noteSave:{closableCleanly:()=>true,flush:async()=>true},historySave:{closableCleanly:()=>true},
    visionBusy:false,visionAttaching:false,referenceFingerprint:()=>'',referenceBaseline:'',
    friendlyVersionDate:x=>x,plainInline:x=>x,closeActionMenus(){},AbortController,
    confirmAction:async()=>true,cancelArmedSuggestion(){},outlineDocuments:new Map(),documentOutline:()=>[],
    fetch:async path=>({ok:true,json:async()=>doc(path.split('/').at(-1))}),closeFind(){},
    loadTitle:title=>{c.titleInput.value=title;},loadEditor:text=>{c.editorText=text;loads.push({id:c.draft?.id,text});},
    awardHook(){},updateContentsTitle(){},renderOutline(){},store:{set(){}},countWords(){},resetPanel(){},
    offerRestore(){},recoveryEntries:()=>[],protectRecoveries(){},protectedRecoveries:new Map(),
    resolveRecoveryEntries:()=>true,edited(){c.dirty=true;},closingTabs:new Set(),showDocs:async()=>{},close:element('tab-close')
  });
  c.run=code=>vm.runInContext(code,c);
  c.run('let pendingRecovery=null;');
  if(source.includes('function beginDraftMutation'))c.run(cut('// Destructive/recovery operations','const recoveryWriter'));
  c.run(cut('let mergePicking=false','\n',)); // the actual declaration
  c.run(cut('let openSequence = 0;','function offerRestore()'));
  c.run(cut("by('merge-docs').onclick=", 'let mergeBoundaryButtons='));
  c.run(cut("by('merge-cancel').onclick=", 'function normalizedDailyGoal'));
  c.run(cut('// Public Mac close is an explicit save handshake','</script>'));
  c.mark=()=>{if(source.includes('function editorCheckpoint'))c.run('mergePreviewCheckpoint=editorCheckpoint()');};
  c.preview=()=>{c.run('mergeDocuments=[doc("A"),doc("B")];mergeOffset=6;');by('merge-dialog').open=true;c.mark();};
  c.version=()=>{by('versions-dialog').open=true;by('version-list').value='v1';c.run('versionSession={draftId:"A",revision:1,title:"A"};loadedVersionPreview={session:versionSession,version:"v1",digest:"fixture"};');};
  c.changeDraft=(id,text)=>{c.draft=doc(id);c.titleInput.value=id;c.editorText=text;c.dirty=true;};
  return c;
}
async function test(name,fn){try{await fn();console.log('PASS',name);return true;}catch(e){console.error('FAIL',name,e.message);return false;}}
(async()=>{
 const results=[];
 results.push(await test('older merge preview cannot replace newer selected pair',async()=>{
   const c=harness(),requests=[];
   c.apiJSON=(path)=>{const d=deferred();requests.push({id:path.split('/').at(-1),...d});return d.promise;};
   c.run('mergePicking=true;mergePicks=["A"];');
   const older=c.run('pickMerge("B")');await tick();assert.equal(requests.length,2);
   await c.run('pickMerge("B")');const newer=c.run('pickMerge("C")');await tick();assert.equal(requests.length,4);
   for(const r of requests.slice(2))r.resolve(c.doc(r.id));await newer;
   for(const r of requests.slice(0,2))r.resolve(c.doc(r.id));await older;
   assert.equal(c.previews.at(-1),'A,C');assert.equal(c.previews.length,1);
 }));
 results.push(await test('merge acknowledgement never clears unrelated dirty text',async()=>{
   const c=harness(),reply=deferred();c.preview();
   c.apiJSON=async(path)=>{assert.equal(path,'/api/merge');return reply.promise;};
   const action=c.by('merge-apply').onclick();await tick();
   c.changeDraft('C','new unrelated words');reply.resolve({id:'A',second:'B',token:'t'});await action;
   assert.equal(c.draft.id,'C');assert.equal(c.editorText,'new unrelated words');assert.equal(c.dirty,true);assert.equal(c.loads.length,0);
 }));
 results.push(await test('version acknowledgement preserves later same-draft typing',async()=>{
   const c=harness(),reply=deferred();c.version();
   c.apiJSON=async()=>reply.promise;
   const action=c.by('version-restore').onclick();await tick();c.editorText='later writing';c.dirty=true;
   reply.resolve({revision:2});await action;
   assert.equal(c.draft.id,'A');assert.equal(c.editorText,'later writing');assert.equal(c.dirty,true);assert.equal(c.loads.length,0);
   assert(c.buffered.some(x=>x.id==='A'&&x.text==='later writing'));
 }));
 results.push(await test('merge reload revalidates after refresh and pending draft fetch',async()=>{
   const c=harness(),reading=deferred();c.preview();c.apiJSON=async()=>({token:'t'});
   c.fetch=async()=>reading.promise;
   const action=c.by('merge-apply').onclick();await tick();
   c.editorText='typed during reload';c.dirty=true;
   reading.resolve({ok:true,json:async()=>c.doc('A','joined',2)});await action;
   assert.equal(c.editorText,'typed during reload');assert.equal(c.dirty,true);assert.equal(c.loads.length,0);
 }));
 results.push(await test('recovery restore never loads A recovery text into B after awaited save',async()=>{
   const c=harness(),save=deferred(),raw=JSON.stringify({title:'A',text:'recovered A only',revision:1,local_only:true,at:1});
   c.recoveryEntries=()=>[{id:'A',raw,key:'synthetic'}];c.dirty=true;c.save=()=>save.promise;
   c.run(cut('function offerRestore()','draftSelect.addEventListener'));c.run('offerRestore()');
   const action=c.by('restore-yes').onclick();await tick();c.changeDraft('B','B current words');c.dirty=false;save.resolve(true);await action;
   assert.equal(c.draft.id,'B');assert.equal(c.editorText,'B current words');assert.equal(c.loads.length,0);
 }));
 results.push(await test('closing a blank tab never deletes a draft or its recovery',async()=>{
   const c=harness();c.id='A';c.draft=c.doc('A','');c.draft.title='Untitled';c.titleInput.value='';c.editorText='';c.openTabs=['A'];
   c.apiJSON=async(path)=>{c.routes.push(path);return {...c.draft,title:'Untitled',text:''};};
   c.run(cut("close.addEventListener('click', async event => {", '      tab.append(close);'));
   await c.close.listeners.click[0]({stopPropagation(){}});
   assert(!c.routes.some(x=>String(x).includes('/api/discard-empty')));assert.equal(c.draft.id,'A');
 }));
 results.push(await test('native close refuses an admitted restore',async()=>{
   const c=harness();c.version();const reply=deferred();c.apiJSON=async()=>reply.promise;
   const action=c.by('version-restore').onclick();await tick();
   const approved=await c.window.__PROSEFORM_NATIVE_PREPARE_CLOSE__();
   reply.resolve({revision:2});await action;
   assert.equal(approved,false);assert.equal(c.document.documentElement.inert,false);
 }));
 results.push(await test('native close reserves admission across awaited save',async()=>{
   const c=harness(),save=deferred();c.preview();c.save=()=>save.promise;let calls=0;c.apiJSON=async()=>{calls++;return {token:'t'};};
   const close=c.window.__PROSEFORM_NATIVE_PREPARE_CLOSE__();await tick();
   const merge=c.by('merge-apply').onclick();await tick();save.resolve(true);
   await merge;assert.equal(await close,true);assert.equal(calls,0);c.window.__PROSEFORM_NATIVE_CANCEL_CLOSE__();
   assert.equal(c.document.documentElement.inert,false);
 }));
 results.push(await test('Undo merge acknowledgement retains title-only change of affected draft',async()=>{
   const c=harness();c.preview();c.apiJSON=async()=>({token:'t'});
   c.fetch=async()=>({ok:true,json:async()=>c.doc('A','joined',2)});
   await c.by('merge-apply').onclick();
   const undo=c.by('merge-toast').children.find(item=>item.textContent==='Undo merge');
   const reply=deferred();c.apiJSON=async()=>reply.promise;
   const action=undo.onclick();await tick();c.titleInput.value='New title while undo waits';
   reply.resolve({id:'A'});await action;
   assert.equal(c.titleInput.value,'New title while undo waits');assert.equal(c.dirty,true);assert.equal(c.conflict,true);
   assert(c.buffered.some(x=>x.title==='New title while undo waits'));
 }));
 results.push(await test('newly surfaced recovery after merge refresh blocks automatic activation',async()=>{
   const c=harness(),refresh=deferred();c.preview();c.apiJSON=async()=>({token:'t'});c.refreshList=()=>refresh.promise;
   const action=c.by('merge-apply').onclick();await tick();c.run('pendingRecovery={id:"A",raw:"protected"}');
   refresh.resolve([]);await action;
   assert.equal(c.loads.length,0);assert.equal(c.run('pendingRecovery.raw'),'protected');
 }));
 results.push(await test('uncertain restore acknowledgement preserves current editor and recovery',async()=>{
   const c=harness(),reply=deferred();c.version();c.apiJSON=async()=>reply.promise;
   const action=c.by('version-restore').onclick();await tick();c.editorText='later words on uncertain result';c.dirty=true;
   reply.reject(new Error('connection interrupted'));await action;
   assert.equal(c.editorText,'later words on uncertain result');assert.equal(c.dirty,true);assert.equal(c.loads.length,0);
   assert(c.buffered.some(x=>x.text==='later words on uncertain result'));
 }));
 results.push(await test('ordinary merge, undo and version restore still reload acknowledged results',async()=>{
   const c=harness();c.preview();c.apiJSON=async()=>({token:'t'});
   c.fetch=async()=>({ok:true,json:async()=>c.doc('A','joined',2)});
   await c.by('merge-apply').onclick();assert.equal(c.editorText,'joined');assert.equal(c.draft.revision,2);
   const undo=c.by('merge-toast').children.find(item=>item.textContent==='Undo merge');assert(undo);
   c.fetch=async()=>({ok:true,json:async()=>c.doc('A','original',3)});await undo.onclick();
   assert.equal(c.editorText,'original');assert.equal(c.draft.revision,3);
   c.version();c.run('versionSession.revision=3');c.fetch=async()=>({ok:true,json:async()=>c.doc('A','version restored',4)});
   await c.by('version-restore').onclick();assert.equal(c.editorText,'version restored');assert.equal(c.draft.revision,4);
 }));
 console.log(results.filter(Boolean).length+'/'+results.length+' public save/close race lanes');
 if(results.some(x=>!x))process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1;});
