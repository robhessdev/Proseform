// Astra workspace. Draft identity and persistence belong to openDraft/save.
// Filing owns path identities. Positions contain only offsets and revisions.
(() => {
'use strict';
if(workspaceProjectMode&&!isolatedTestProfile)document.title='Proseform V2';
// Adapted from this repository's desktop/close_bridge.js editor section.
// Chrome's native stack misses range-based markup changes. Install the same
// bounded, draft-local undo model without loading the native close/URL bridge.
function installBrowserHistory() {
  if (editorHistory || window.__PROSEFORM_REQUEST_CLOSE__) return;
  let states = [], position = -1, suppress = false, groupOpen = false, lastEdit = 0, forceBoundary = true, totalChars = 0;
  const snapshot = () => ({text:readEditor().text, selection:readEditorRange() || [0,0]});
  const reset = () => { states=[snapshot()];position=0;totalChars=states[0].text.length;groupOpen=false;forceBoundary=true;updateHistoryButtons(); };
  const rememberSelection = () => { if(states[position]) states[position].selection=readEditorRange() || states[position].selection; };
  const insertedText = (before, after) => {
    let start=0;
    while(start<before.length && start<after.length && before[start]===after[start]) start++;
    let beforeEnd=before.length,afterEnd=after.length;
    while(beforeEnd>start && afterEnd>start && before[beforeEnd-1]===after[afterEnd-1]) { beforeEnd--;afterEnd--; }
    return after.slice(start,afterEnd);
  };
  const record = () => {
    if (suppress) return;
    const next=snapshot();
    if(states[position]?.text === next.text) return;
    const previous=states[position];
    const now=Date.now();
    const startNew = !groupOpen || forceBoundary || now-lastEdit>500;
    if(startNew) {
      for(const state of states.slice(position+1)) totalChars-=state.text.length;
      states=states.slice(0,position+1);states.push(next);position=states.length-1;
      totalChars+=next.text.length;
    } else {
      totalChars+=next.text.length-previous.text.length;
      states[position]=next;
    }
    groupOpen=true;lastEdit=now;forceBoundary=false;
    // A space or punctuation ends the current word group; it stays with the word just typed.
    const inserted=insertedText(previous.text,next.text);
    if (/\s|[.,!?;:()[\]{}"'“”‘’—–-]/u.test(inserted)) { groupOpen=false;forceBoundary=true; }
    while(states.length>2 && (states.length>500 || totalChars>20000000)) {
      totalChars-=states[0].text.length;states.shift();position--;
    }
    updateHistoryButtons();
  };
  editorHistory = {
    handles:()=>document.activeElement === editor || !document.activeElement?.matches?.('input,textarea,select,[contenteditable]'),
    can:command=>command==='undo' ? position>0 : position<states.length-1,
    run:command=>{
      if(!editorHistory.can(command)) return;
      groupOpen=false;forceBoundary=true;
      position+=command==='undo' ? -1 : 1;
      const state=states[position];suppress=true;
      try {
        editor.innerHTML=editorHTML(state.text)+(state.text.endsWith('\n')?'<br>':'');
        editorSource=null;editor.focus({preventScroll:true});
        setEditorSelection(...state.selection);
        editor.dispatchEvent(new Event('input',{bubbles:true}));
      } finally { suppress=false;updateHistoryButtons(); }
    },
  };
  const originalLoad = loadEditor;
  loadEditor = text => { originalLoad(text);reset(); };
  document.addEventListener('beforeinput', event=>{
    if(event.target!==editor || suppress) return;
    if(event.cancelable && ['historyUndo','historyRedo'].includes(event.inputType)) {
      event.preventDefault();event.stopImmediatePropagation();
      editorHistory.run(event.inputType==='historyUndo'?'undo':'redo');return;
    }
    rememberSelection();
    if(event.inputType==='insertFromPaste' || event.inputType==='insertFromDrop') forceBoundary=true;
  },true);
  document.addEventListener('input', event=>{
    if(event.target!==editor || suppress) return;
    if(['historyUndo','historyRedo'].includes(event.inputType)) {
      editorHistory.run(event.inputType==='historyUndo'?'undo':'redo');return;
    }
    record();
  });
  document.addEventListener('keydown',event=>{
    if(event.target===editor && ['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End','PageUp','PageDown'].includes(event.key)) {
      groupOpen=false;forceBoundary=true;
    }
  },true);
  document.addEventListener('pointerdown',event=>{
    if(event.target===editor || editor.contains?.(event.target)) { groupOpen=false;forceBoundary=true; }
  },true);
  document.addEventListener('keydown',event=>{
    if(event.target!==editor || !(event.metaKey || event.ctrlKey) || event.altKey || event.key.toLowerCase()!=='z') return;
    event.preventDefault();event.stopImmediatePropagation();
    editorHistory.run(event.shiftKey?'redo':'undo');
  },true);
  const transaction = change => {
    const outer = !suppress;
    if(outer) { rememberSelection();groupOpen=false;forceBoundary=true; }
    suppress=true;
    try { return change(); }
    finally { suppress=!outer;if(outer) { record();groupOpen=false;forceBoundary=true; } }
  };
  const originalInsert = insertEditorText;
  const typedTransaction = change => {
    const outer = !suppress;
    if(outer) rememberSelection();
    suppress=true;
    try { return change(); }
    finally { suppress=!outer;if(outer) record(); }
  };
  insertEditorText = (...args) => {
    const change=()=>originalInsert(...args.slice(0,3));
    return args[3]===true ? typedTransaction(change) : transaction(change);
  };
  const nativeMarkup = applyMarkup;
  applyMarkup = (edit, caret, typed = false) => (typed ? typedTransaction : transaction)(() => {
    const before=readEditor().text,expected=before.slice(0,edit.left)+edit.lines+before.slice(edit.right);
    const changed=nativeMarkup(edit,caret);
    if(changed && readEditor().text!==expected) {
      editor.innerHTML=editorHTML(expected)+(expected.endsWith('\n')?'<br>':'');
      editorSource=null;setEditorSelection(caret);
      editor.dispatchEvent(new Event('input',{bubbles:true}));
    }
    return changed;
  });
  reset();
}
installBrowserHistory();
const lib = window.astraLibrary;
const el = (tag, cls='', text='') => Object.assign(document.createElement(tag), {className:cls, textContent:text});
const button = (label, action, cls='') => {
  const node = el('button', cls, label);
  node.type = 'button';
  node.onclick = action;
  return node;
};
const currentDoc = () => libraryDocs.find(doc => doc.id === draft?.id) || draft;
const branch = doc => lib.branch(doc?.folder_id);
const storyOf = doc => lib.root(branch(doc)[0]?.id);
const label = doc => titles[doc?.id] || doc?.title || 'Untitled';
const read = (key, fallback) => {
  try { return JSON.parse(store.get(key)) ?? fallback; } catch { return fallback; }
};
const placeKey = id => 'astra-position-' + id;
let lastRange, positionTimer;
function remember() {
  if (!draft || app.hidden || dirty || conflict) return;
  const [start,end] = readEditorRange() || lastRange || [0,0];
  store.set(placeKey(draft.id), JSON.stringify({start,end,top:editorViewport.scrollTop,revision:draft.revision}));
}
function deferPosition() {
  clearTimeout(positionTimer);
  positionTimer = setTimeout(remember,350);
}
document.addEventListener('selectionchange', () => {
  if (!app.hidden && document.activeElement === editor) {
    lastRange = readEditorRange() || lastRange;
    deferPosition();
  }
});
editorViewport.addEventListener('scroll', deferPosition);
window.addEventListener('pagehide', remember);
window.addEventListener('astra-leave', remember);
window.addEventListener('astra-open', () => {
  const pos = read(placeKey(draft.id), {});
  const valid = pos.revision === draft.revision && Number.isInteger(pos.start) && pos.start >= 0 &&
    Number.isInteger(pos.end) && pos.start <= pos.end && pos.end <= draft.text.length;
  lastRange = valid ? [pos.start,pos.end] : [0,0];
  setEditorSelection(...lastRange);
  editorViewport.scrollTop = valid ? pos.top : 0;
  renderContext();
  requestAnimationFrame(() => by('tabs').querySelector('.active')?.scrollIntoView({block:'nearest',inline:'nearest'}));
});

// One persistent navigation rail. Existing navigation and draft handlers stay
// authoritative; their original controls now live in lightweight popovers.
const bar = el('header','astra-bar');
bar.innerHTML = '<div class="astra-brand"></div><div class="astra-actions"></div>';
document.body.prepend(bar);
const actions = bar.lastElementChild;
const footer = by('writing-toolbar'), toolsFooter = by('writing-toolbar-controls');
const tools = el('div','astra-trail'); // reserved only for transient Focus controls
tools.id='astra-focus-controls';
tools.hidden=true;
document.body.append(tools);
const quick = button('', findDraft,'astra-quick');
quick.setAttribute('aria-label','Find draft (⌘K)');
const status = button('', () => conflict ? recover() : pendingRecovery ? by('restore-yes').focus() :
  (dirty || displayedSaveState==='Not saved') ? window.__PROSEFORM_SAVE__() : showVersions(),'astra-status');
const count = button('', () => {
  goalTrigger=count;
  if(goalMenu.matches(':popover-open'))goalMenu.hidePopover();else goalMenu.showPopover();
},'astra-count');
const viewSwitch=button('Write',()=>{},'astra-view-switch');
const viewTitle=el('span','','Write');
viewSwitch.replaceChildren(viewTitle);
const draftSwitch=button('',()=>{},'astra-draft-switch');
const draftName=el('span','','Untitled');let currentDraftLabel='Untitled';
draftSwitch.append(draftName);
const nav=el('nav','astra-view-menu');
nav.id='astra-view-menu';nav.setAttribute('aria-label','Workspace views');
const draftStrip=el('section','astra-draft-strip');draftStrip.id='astra-draft-strip';
draftStrip.setAttribute('aria-label','Open drafts');draftStrip.hidden=true;
const tabsDock=by('dock-drafts'), tabLane=tabsDock.querySelector('.tabs');
const draftActions=el('div','astra-draft-actions');
const newDraft=by('new-tab'), mergeDrafts=by('merge-docs');
newDraft.textContent='+';
newDraft.title='New draft';newDraft.setAttribute('aria-label','New draft');
draftActions.append(mergeDrafts,newDraft);
const scrollLeft=button('‹',()=>tabLane.scrollBy({left:-Math.max(100,tabLane.clientWidth*.72),behavior:'auto'}),'astra-tab-scroll');
const scrollRight=button('›',()=>tabLane.scrollBy({left:Math.max(100,tabLane.clientWidth*.72),behavior:'auto'}),'astra-tab-scroll');
scrollLeft.setAttribute('aria-label','Scroll open drafts left');scrollLeft.title='Scroll drafts left';
scrollRight.setAttribute('aria-label','Scroll open drafts right');scrollRight.title='Scroll drafts right';
scrollLeft.hidden=scrollRight.hidden=true;
tabsDock.insertBefore(scrollLeft,tabLane);tabsDock.append(scrollRight,draftActions);
draftStrip.append(tabsDock);bar.after(draftStrip);
tabsDock.hidden=false;
draftSwitch.setAttribute('aria-controls',draftStrip.id);
draftSwitch.setAttribute('aria-expanded','false');
function updateStripOverflow(){
  if(draftStrip.hidden)return;
  // Use the available width before adding the overflow buttons, so closing a
  // draft can remove unnecessary navigation affordances without a resize loop.
  const natural=Array.from(by('tabs').children).reduce((width,node)=>width+node.getBoundingClientRect().width,0)+Math.max(0,openTabs.length-1)*4;
  const available=tabsDock.clientWidth-draftActions.offsetWidth-32;
  const overflow=natural>available;
  scrollLeft.hidden=scrollRight.hidden=!overflow;
  scrollLeft.disabled=tabLane.scrollLeft<=2;
  scrollRight.disabled=tabLane.scrollLeft+tabLane.clientWidth>=tabLane.scrollWidth-2;
}
tabLane.addEventListener('scroll',updateStripOverflow);
new ResizeObserver(updateStripOverflow).observe(tabsDock);
new ResizeObserver(updateStripOverflow).observe(tabLane);
function updateDraftSwitch(){
  const title=currentDraftLabel;
  draftName.textContent=draftStrip.hidden?title:'Hide tabs';
  draftSwitch.title=(draftStrip.hidden?'Show':'Hide')+' open drafts · '+title;
  draftSwitch.setAttribute('aria-label',title+' · '+(draftStrip.hidden?'Show':'Hide')+' open drafts');
  draftSwitch.setAttribute('aria-expanded',String(!draftStrip.hidden));
}
function revealCurrentTab(){
  if(draftStrip.hidden)return;
  const tab=by('tabs').querySelector('.tab.active');
  if(tab){const row=tabLane.getBoundingClientRect(),box=tab.getBoundingClientRect();
    if(box.left<row.left)tabLane.scrollLeft+=box.left-row.left;
    else if(box.right>row.right)tabLane.scrollLeft+=box.right-row.right;
  }
  updateStripOverflow();
}
document.body.append(nav);
const savePosition=()=>{
  const range=readEditorRange()||lastRange, top=editorViewport.scrollTop, id=draft?.id, text=readEditor().text;
  return ()=>{if(id&&draft?.id===id&&range&&!app.hidden&&readEditor().text===text){setEditorSelection(...range);editorViewport.scrollTop=top;}};
};
function menuPosition(menu, trigger, above=false) {
  if(!menu.matches(':popover-open'))return;
  const r=trigger.getBoundingClientRect(), w=menu.offsetWidth, h=menu.offsetHeight;
  const preferred=above?r.top-h-8:r.bottom+8;
  menu.style.left=Math.max(8,Math.min(r.left,innerWidth-w-8))+'px';
  menu.style.top=Math.max(8,Math.min(preferred,innerHeight-h-8))+'px';
}
function connectPopover(menu,trigger,above=false,format=false){
  menu.setAttribute('popover','auto');
  trigger.setAttribute('aria-controls',menu.id);
  trigger.setAttribute('aria-expanded','false');
  let restore=null, keyboardDismiss=false, closing=false;
  // Light dismissal can run before click when the trigger is pressed again.
  trigger.addEventListener('pointerdown',()=>{closing=menu.matches(':popover-open');});
  menu.addEventListener('keydown',event=>{
    if(event.key==='Escape' && event.target.closest?.(':popover-open')===menu)keyboardDismiss=true;
  });
  trigger.addEventListener('mousedown',event=>{if(document.activeElement===editor)event.preventDefault();});
  trigger.addEventListener('click',event=>{
    if(format){event.stopImmediatePropagation();event.preventDefault();}
    if(menu.matches(':popover-open')){menu.hidePopover();return;}
    if(closing && event.detail>0){closing=false;return;}
    if(format)menu.hidden=false;
    keyboardDismiss=false;restore=app.hidden||trigger.closest('dialog')?null:savePosition();
    if(menu===nav)menu.toggleAttribute('data-pointer-opened',event.detail>0);
    menu.showPopover();
    menuPosition(menu,trigger,above);
    (menu===nav&&menu.querySelector('[aria-current=page]') || menu.querySelector('button:not([hidden]):not(:disabled),[role=tab]'))?.focus({preventScroll:true});
  },format);
  menu.addEventListener('toggle',()=>{
    const open=menu.matches(':popover-open');
    trigger.setAttribute('aria-expanded',String(open));
    if(open)menuPosition(menu,trigger,above);
    else{
      if(format)menu.hidden=true;
      const keep=restore, keyboard=keyboardDismiss;
      restore=null;keyboardDismiss=false;
      requestAnimationFrame(()=>{
        if(keep)keep();
        if(keyboard&&trigger.offsetWidth)trigger.focus({preventScroll:true});
      });
    }
  });
  window.addEventListener('resize',()=>menuPosition(menu,trigger,above));
  return ()=>{if(menu.matches(':popover-open'))menu.hidePopover();};
}
const closeViews=connectPopover(nav,viewSwitch);
nav.addEventListener('keydown',event=>{
  nav.removeAttribute('data-pointer-opened');
  if(!['ArrowUp','ArrowDown','Home','End'].includes(event.key))return;
  const buttons=[...nav.querySelectorAll('button')], at=buttons.indexOf(document.activeElement);
  if(!buttons.length)return;
  event.preventDefault();
  buttons[event.key==='Home'?0:event.key==='End'?buttons.length-1:(at+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length].focus();
});
function closeDrafts(){
  if(draftStrip.hidden)return;
  if(mergePicking){mergePicking=false;mergePicks=[];renderTabs();}
  draftStrip.hidden=true;updateDraftSwitch();
}
draftSwitch.addEventListener('click',event=>{
  const restore=savePosition(), keyboard=event.detail===0;
  if(draftStrip.hidden){
    draftStrip.hidden=false;tabsDock.hidden=false;
    draftTabsMinimized=false;updateDraftTabs();updateDraftSwitch();
    requestAnimationFrame(revealCurrentTab);
  }else closeDrafts();
  requestAnimationFrame(()=>{restore();if(keyboard)draftSwitch.focus({preventScroll:true});});
});
draftSwitch.addEventListener('keydown',event=>{
  if(!draftStrip.hidden && event.key==='ArrowDown'){
    event.preventDefault();
    (by('tabs').querySelector('.tab.active')||by('tabs').querySelector('.tab')||newDraft).focus();
  }
});
draftStrip.addEventListener('keydown',event=>{
  if(event.key==='Escape' && !mergePicking){closeDrafts();draftSwitch.focus({preventScroll:true});}
});
const formatTrigger=document.querySelector('[data-dock="dock-format"]');
document.querySelector('[popovertarget="voice-tools"]').after(formatTrigger);
const formatDock=by('dock-format'),formatHome=formatDock.parentNode;
let formatMode='',formatRestore=null,formatKeyboardDismiss=false;
function inlineFormatFits(){
  return formatDock.getBoundingClientRect().right<=bottomMeta.getBoundingClientRect().left-5 &&
    formatDock.scrollWidth<=formatDock.clientWidth+2;
}
function closeFormat({restore=true,keyboard=false}={}){
  if(!formatMode)return;
  const keep=formatRestore, mode=formatMode;
  formatMode='';formatRestore=null;formatKeyboardDismiss=false;
  if(mode==='popover' && formatDock.matches(':popover-open'))formatDock.hidePopover();
  for(const nested of [by('font-menu'),by('zoom-menu')])if(nested.matches(':popover-open'))nested.hidePopover();
  formatDock.hidden=true;formatDock.removeAttribute('popover');formatHome.append(formatDock);
  footer.removeAttribute('data-format-expanded');formatTrigger.setAttribute('aria-expanded','false');
  if(restore&&keep)requestAnimationFrame(()=>{keep();if(keyboard)formatTrigger.focus({preventScroll:true});});
}
function openFormat(forcePopover=false,keyboard=false){
  formatRestore=savePosition();
  const restore=formatRestore;
  const ready=()=>{restore();if(keyboard)formatDock.querySelector('button')?.focus({preventScroll:true});};
  formatTrigger.setAttribute('aria-expanded','true');
  formatDock.hidden=false;
  // Desktop tools follow Format on the existing rail; Settings and Voice
  // stay reachable. If the measured layout does not fit before save/count, use
  // the same original controls as a compact anchored popover instead.
  if(!forcePopover){
    formatMode='inline';footer.dataset.formatExpanded='inline';
    formatTrigger.after(formatDock);
    if(inlineFormatFits()){requestAnimationFrame(ready);return;}
    footer.removeAttribute('data-format-expanded');formatHome.append(formatDock);
  }
  formatMode='popover';formatDock.setAttribute('popover','auto');formatDock.showPopover();
  menuPosition(formatDock,formatTrigger,true);
  requestAnimationFrame(ready);
}
formatTrigger.addEventListener('click',event=>{
  event.stopImmediatePropagation();event.preventDefault();
  if(formatMode){closeFormat({keyboard:event.detail===0});return;}
  closeActionMenus();
  if(by('voice-tools').matches(':popover-open'))by('voice-tools').hidePopover();
  openFormat(false,event.detail===0);
},true);
formatDock.addEventListener('toggle',()=>{
  if(formatMode==='popover'&&!formatDock.matches(':popover-open'))closeFormat({keyboard:formatKeyboardDismiss});
});
formatDock.addEventListener('keydown',event=>{if(event.key==='Escape')formatKeyboardDismiss=true;});
document.addEventListener('pointerdown',event=>{
  if(formatMode==='popover'&&editorViewport.contains(event.target))formatRestore=null;
  if(formatMode==='inline'&&!formatDock.contains(event.target)&&!formatTrigger.contains(event.target)&&!event.target.closest('#font-menu,#zoom-menu')){
    // Let a deliberate click in the manuscript place the cursor naturally.
    closeFormat({restore:!editorViewport.contains(event.target)});
  }
},true);
document.addEventListener('keydown',event=>{
  if(formatMode==='inline'&&event.key==='Escape'&&!document.querySelector('#font-menu:popover-open,#zoom-menu:popover-open,dialog[open]')){
    event.preventDefault();event.stopImmediatePropagation();closeFormat({keyboard:true});
  }
},true);
window.addEventListener('resize',()=>{
  if(formatMode==='inline'&&!inlineFormatFits()){closeFormat({restore:false});openFormat(true);}
  else if(formatMode==='popover')menuPosition(formatDock,formatTrigger,true);
});
writingToolbarToggle.addEventListener('click',()=>closeFormat(),true);
by('toggle-draft-tabs').hidden=true;
draftTabsMinimized=false;
const nativeMenuAction=window.__PROSEFORM_MENU_ACTION__;
window.__PROSEFORM_MENU_ACTION__=async action=>{
  if(action==='tabs'){if(app.hidden)await navigate('writing');if(!app.hidden)draftSwitch.click();return;}
  // Native File commands are workspace actions, not commands that operate on
  // a hidden editor underneath a planning page. Respect the event editor's
  // existing save/discard gate and leave unrelated open dialogs alone.
  if(['new','export'].includes(action)&&(app.hidden||library.open)){
    if(document.querySelector('dialog[open]:not(#pf-drive):not(#history-event-dialog)'))return;
    await selectView('writing');
    if(app.hidden||document.querySelector('dialog[open]'))return;
  }
  if(action==='export'&&!draft){flash('Open a draft before exporting Word.');return;}
  if(action==='toolbar' && app.hasAttribute('data-quiet'))focusMode(false);
  return nativeMenuAction(action);
};
by('new-tab').addEventListener('click',()=>{
  // The existing new-draft action opens File to name it. Keep the anchor
  // visible even when invoked from the native menu or a writing shortcut.
  if(app.hasAttribute('data-quiet'))focusMode(false);
  if(writingToolbarControls.hidden){
    setWritingToolbarHidden(false);
    store.set(writingToolbarKey,'0');
  }
},true);
window.addEventListener('astra-open',()=>requestAnimationFrame(revealCurrentTab));
let viewReturn=null;
async function selectView(view) {
  closeViews();
  if(view===(library.open?'library':document.body.dataset.page))return;
  if(library.open){
    library.close();
    // Let the dialog return the selection before leaving the manuscript.
    await Promise.resolve();
  }
  if(view==='library'){
    if(app.hidden)await navigate('writing');
    if(!app.hidden)window.__PROSEFORM_DRIVE_DOCS__();
    return;
  }
  if(!app.hidden && view!=='writing')viewReturn=savePosition();
  return navigate(view);
}
const viewNames={library:'Library',writing:'Write',storyboard:'Storyboard',history:'Timeline',vision:'Vision'};
for (const [view,name] of Object.entries(viewNames)) {
  const node=button(name,()=>selectView(view));node.dataset.page=view;nav.append(node);
}
const storyLabel=el('span','astra-story-label');
const back=button('← Write',()=>selectView('writing'),'astra-back');
actions.before(viewSwitch,storyLabel,draftSwitch);
bar.append(back);
actions.append(quick);
const bottomMeta=el('div','astra-bottom-meta');
bottomMeta.append(count,status,writingToolbarToggle);
footer.append(bottomMeta);
for(const toggle of [writingToolbarToggle]){
  toggle.addEventListener('mousedown',event=>event.preventDefault());
  toggle.addEventListener('click',()=>requestAnimationFrame(savePosition()),true);
}
function reflectSwitch(view) {
  for (const item of nav.querySelectorAll('[data-page]')) {
    if (item.dataset.page === view) item.setAttribute('aria-current','page');
    else item.removeAttribute('aria-current');
  }
  viewTitle.textContent=viewNames[view]||'Write';
  viewSwitch.setAttribute('aria-label','View: '+viewTitle.textContent);
  viewSwitch.title='Switch workspace view'+(activeStory?.name?' · '+activeStory.name:'');
}
function reflectPage(view) {
  document.body.dataset.page=view;
  if(view!=='writing'&&app.hasAttribute('data-quiet'))focusMode(false);
  reflectSwitch(view);
  storyLabel.textContent=activeStory?.name||'';
  storyLabel.hidden=true;back.hidden=true;
  viewSwitch.setAttribute('aria-description','Current story: '+(activeStory?.name||'Library'));
  draftSwitch.hidden=view!=='writing';
  quick.hidden=view!=='writing';
  closeViews();if(view!=='writing')closeDrafts();closeFormat();
  if(view==='writing'&&viewReturn){const restore=viewReturn;viewReturn=null;requestAnimationFrame(restore);}
}
window.addEventListener('astra-view',event=>reflectPage(event.detail));
reflectPage('writing');
// Each workspace already has a named view and a primary page heading.
// Keep story identity available from the story switcher/Library, not a repeated
// decorative title above every planning canvas. Retain the accessible headings.
// The empty-board actions themselves are self-explanatory; concise instructions
// remain in Help rather than underneath the actual work. These legacy tip nodes
// may still be updated by their original renderers, but are no longer attached.
storyboardTip?.remove();
historyTip?.remove();
function renderContext() {
  const doc = currentDoc();
  mergeDrafts.hidden=openTabs.length<2;
  mergeDrafts.disabled=openTabs.length<2;
  currentDraftLabel=doc?label(doc):'No draft open';
  updateDraftSwitch();
  requestAnimationFrame(updateStripOverflow);
  if (!doc) return;
  by('pfd-close').title='Return to '+label(doc);
  by('pfd-close').setAttribute('aria-label','Return to writing · '+label(doc));
  by('pfd-close').querySelector('span').textContent='← Write';
  if(draft && doc.id===draft.id){
    for(const key of ['folder','folder_id','location_revision','local_only','reference'])if(key in doc)draft[key]=doc[key];
    by('new-tab').title='New draft in '+(doc.folder||activeStory?.name||'Unfiled');
  }
  // Library owns a short story-scoped search label, with its own Trash state.
  back.setAttribute('aria-label','Return to writing · '+label(doc));
  back.title = 'Return to '+label(doc);

}
function reflectSave() {
  status.textContent = conflict ? 'Save both copies' : pendingRecovery ? 'Recovery pending' : displayedSaveState === 'Saved' ? 'Saved locally' :
    displayedSaveState === 'Not saved' ? 'Retry save' : displayedSaveState;
  status.classList.toggle('saved',!dirty && !conflict && !pendingRecovery && displayedSaveState === 'Saved');
  status.title = pendingRecovery && !conflict?'Review unsaved changes':conflict ? 'Keep your edits in a separate draft' : dirty || displayedSaveState==='Not saved' ? 'Save now' : 'Review saved versions';
  status.classList.toggle('warning', conflict || !!pendingRecovery || displayedSaveState === 'Not saved');
  const unsafe = dirty || conflict || !!pendingRecovery || displayedSaveState !== 'Saved';
  document.body.toggleAttribute('data-astra-unsaved',Boolean(unsafe));
  if(unsafe && status.textContent==='Saved locally')status.textContent='Unsaved';

}
new MutationObserver(reflectSave).observe(by('restore'),{attributes:true,childList:true,subtree:true});
window.addEventListener('astra-open',reflectSave);
window.addEventListener('astra-index', renderContext);
window.addEventListener('astra-save', () => { reflectSave(); if (!dirty) deferPosition(); });
window.addEventListener('astra-count', () => {
  count.textContent = wordsCount.textContent + ' words';
  count.title = by('page-count').textContent + ' estimated pages · Draft session goal';
});

// A stale revision cannot be navigated away from. Only release the buffer
// after a separate save is acknowledged and the editor still matches it.
async function recover() {
  if (!conflict || !draft || status.disabled) return;
  status.disabled = true;
  const id = draft.id, text = readEditor().text, title = titleInput.value;
  try {
    bufferEdits();
    const copy = await apiJSON('/api/recovery-copy',{id,title,text,local_only:draft.local_only});
    await refreshList();
    if (draft?.id !== id || readEditor().text !== text || titleInput.value !== title) {
      flash('A copy was saved. Newer edits are still here. Save both again.'); return;
    }
    clearEditBuffer(id,{title,text,revision:draft.revision},editRecovery);
    conflict = dirty = false;
    await openDraft(copy.id);
    if (draft?.id !== id && draft?.id !== copy.id) return;
    if (draft?.id !== copy.id) {
      conflict = dirty = true;
      bufferEdits(); setSaveState('Not saved');
      flash('A copy was saved but could not be opened. Your edits are still here.'); return;
    }
    editor.focus({preventScroll:true});
    flash('Both versions saved. You are editing the recovered copy.');
  } catch (err) { flash(err.message || 'Keep this draft open. Could not save the copy.'); }
  finally { status.disabled = false; }
}

const picker = el('dialog','astra-picker');
picker.setAttribute('aria-label','Find a draft');
picker.innerHTML = '<input type="search" aria-label="Find by draft or folder" placeholder="Find a draft, scene or chapter…" autofocus><div class="astra-results"></div><small>↑ ↓  Move     ↵  Open     Esc  Cancel</small>';
document.body.append(picker);
const search = picker.firstElementChild, results = search.nextElementSibling;
let cursor;
async function activate(id) {
  if (app.hidden) await navigate('writing');
  if (app.hidden) return;
  if (draft?.id !== id) await openDraft(id);
  if (draft?.id === id) editor.focus({preventScroll:true});
}
// Focus restoration after a search field closes can move the caret to zero.
let origin;
function pinPosition() {
  remember();
  origin = {id:draft?.id,range:readEditorRange() || lastRange,top:editorViewport.scrollTop};
}
function unpinPosition() {
  if (origin?.id === draft?.id && origin?.range) {
    setEditorSelection(...origin.range);
    editorViewport.scrollTop = origin.top;
  }
  origin = null;
}
for (const modal of [picker,by('pf-drive')]) {
  modal.addEventListener('beforetoggle', event => {
    if (event.newState === 'open') pinPosition();
    else queueMicrotask(unpinPosition);
  });
}
function findDraft() {
  cancelArmedSuggestion();
  search.value = '';
  search.oninput();
  picker.showModal();
  search.focus();
}
function select(index) {
  if (!results.children.length) return;
  cursor = Math.max(0,Math.min(index,results.children.length-1));
  for (const row of results.children) row.classList.toggle('chosen',row === results.children[cursor]);
  results.children[cursor].scrollIntoView({block:'nearest'});
}
search.oninput = () => {
  const terms = search.value.toLowerCase().trim().split(/\s+/);
  results.replaceChildren();
  for (const doc of libraryDocs.filter(d => terms.every(t => (label(d)+' '+d.folder).toLowerCase().includes(t)))) {
    const row = button(label(doc), () => { picker.close(); activate(doc.id); });
    row.append(el('small','',doc.folder?.replaceAll('/','  /  ') || 'Unfiled'));
    results.append(row);
  }
  if (!results.children.length) results.textContent = 'No matching drafts';
  select(0);
};
search.onkeydown = event => {
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();picker.close();return;}
  if (event.key === 'Enter') results.children[cursor]?.click();
  else if (['ArrowDown','ArrowUp'].includes(event.key)) select(cursor + (event.key === 'ArrowDown' ? 1 : -1));
  else return;
  event.preventDefault();
};
document.addEventListener('keydown', event => {
  if (document.querySelector('dialog[open]')) return;
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault(); findDraft();
  }
});

// Original line drawings in a common 24-unit grid.
const paths = {
  mark:'M3 21h18M6 21V6l8-3v18M14 5h4v16M10 13h.2M19 1v5m-2-2.5h4',
  binder:'M3 4h18v16H3zM9 4v16M5.7 8h.6m-.6 3h.6',
  book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  page:'M5 2h10l4 4v16H5zM14 3v5h5M9 12h6m-6 4h4',
  focus:'M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4M9 12h6',
  glass:'M16 10a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0ZM15 15l6 6',
  feather:'M3 21 15 9M6 18l1-6 8-8q3-3 6-1 1 5-3 9h-4l1 2-4 3Z',
  down:'m6 9 6 6 6-6', check:'m4 12 5 5L20 6',
  shelf:'M4 4v16m5-16v16M14 5l6 14', plus:'M5 12h14M12 5v14',
  undo:'M9 14 4 9l5-5M4 9h11a6 6 0 0 1 0 12h-2',
  redo:'m15 14 5-5-5-5M20 9H9a6 6 0 0 0 0 12h2'
};
function icon(key) {
  const box = el('span','astra-icon');
  box.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[key]+'"/></svg>';
  return box;
}
function landscape(id, wide=false) {
  // Layered shoreline engraved in SVG. Stable sky and palette per story.
  const seed = [...id].reduce((v,c) => v+c.charCodeAt(0),0);
  const n = wide ? 'folio' : 'spine';
  const palette = [['#182843','#577584','#efba78'],['#252442','#806495','#f5c7ae'],['#0f2535','#357077','#efc894']][seed%3];
  const stars = Array.from({length:63},(_,i) => '<circle cx="'+(i*113%613)+'" cy="'+((i*i*19+seed)%78)+'" r="'+(.33+i%4*.18)+'"/>').join('');
  const glints = Array.from({length:40},(_,i) => '<path d="M'+(424+(i*23%37)-18)+' '+(106+i*1.3)+'h'+(1+i%14)+'"/>').join('');
  const trees = Array.from({length:30},(_,i) => {
    const h = 12 + i*i*7%25 + (i>18?18:0);
    return '<path transform="translate('+(486+i*5)+' '+(121-i*1.05)+') scale('+(h/48)+')" d="M0 0v-8h-9l6-12h-4l5-13h-2l4-15 4 15H2l5 13H3L9-8H1v8Z"/>';
  }).join('');
  return `<svg class="astra-art" aria-hidden="true" viewBox="0 0 620 160" preserveAspectRatio="xMaxYMid slice">
    <defs>
      <linearGradient id="${n}sky" x2="0" y2="1">
        <stop stop-color="${palette[0]}"/><stop offset=".44" stop-color="${palette[1]}"/>
        <stop offset=".66" stop-color="${palette[2]}"/><stop offset=".68" stop-color="${palette[1]}"/><stop offset="1" stop-color="${palette[0]}"/>
      </linearGradient>
      <radialGradient id="${n}glow"><stop stop-color="#ffe1a3" stop-opacity=".63"/><stop offset="1" stop-color="#ffe1a3" stop-opacity="0"/></radialGradient>
    </defs>
    <path fill="url(#${n}sky)" d="M0 0h620v160H0z"/>
    <g fill="#fff8d8">${stars}<path d="m378 21 1 4 4 1-4 1-1 4-1-4-4-1 4-1Z"/></g>
    <circle cx="430" cy="62" r="77" fill="url(#${n}glow)"/>
    <circle cx="430" cy="62" r="23" fill="#ffe3a7"/>
    <g fill="#fff1ce" opacity=".35"><path d="M350 59h82l-40 2zM415 68h70l-56 2zM440 49h110l-88 2z"/></g>
    <path fill="#182941" opacity=".38" d="M0 78 255 47 332 78 359 72 391 82 420 89 478 69 505 73 564 47 620 65V104H0Z"/>
    <path fill="#253a4c" opacity=".75" d="M0 54 258 60 327 79 356 80 390 94 439 100 473 94 505 83 532 78 557 64 620 52v53H0Z"/>
    <path fill="#142938" d="M0 61 266 70 339 94 387 101 401 105H0ZM450 105l51-11 31-1 48-14 40-12v39Z"/>
    <g stroke="#fff1ca" opacity=".34" stroke-width=".8">${glints}<path d="M245 116h65m60-6h45m40 6h45m-163 7h44m7 10h33m63 2h61"/></g>
    <g fill="#101e2d"><path d="M469 119 496 110 509 110 542 95 562 92 620 69v59ZM513 103l4-37h6l4 37ZM513 66h14v3h-14zM513 57l7-6 7 6Z"/>
    <path fill="#ffda8c" stroke="#142536" stroke-width="1.5" d="M516 58h8v7h-8Z"/>${trees}</g>
    <path fill="#0a1625" d="M0 70 150 95 279 106 334 134 405 160H0ZM455 160 520 137 567 130 620 94v66Z"/>
  </svg>`;
}
function doorway(){
  const image=new Image(29,29);
  image.src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA2NCA2NCI+PHJlY3QgeD0iMyIgeT0iMyIgd2lkdGg9IjU4IiBoZWlnaHQ9IjU4IiByeD0iMTAiIGZpbGw9IiMyNjM1NDciLz48cmVjdCB4PSIxNyIgeT0iMTQiIHdpZHRoPSIzMCIgaGVpZ2h0PSIzNiIgcng9IjMiIGZpbGw9Im5vbmUiIHN0cm9rZT0iI2U0ZGRjOCIgc3Ryb2tlLXdpZHRoPSIzIi8+PHBhdGggZD0iTTIzIDI1aDE4TTIzIDMyaDE4TTIzIDM5aDExIiBzdHJva2U9IiNlNGRkYzgiIHN0cm9rZS13aWR0aD0iMyIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIi8+PC9zdmc+";image.alt='Proseform';image.className='astra-doorway';
  return image;
}
document.querySelector('.astra-brand').replaceChildren(doorway());
quick.prepend(icon('glass'));
quick.title='Find draft (⌘K)';
// Keep the original buttons, handlers, shortcuts, enabled state and labels.
// A deliberately larger, crisp line drawing replaces the tiny text glyphs.
for(const action of ['undo','redo'])by(action).replaceChildren(icon(action));
viewSwitch.append(icon('down'));
draftSwitch.append(icon('down'));
const binder = button('Contents', () => by('toggle-left').click(), 'astra-binder');
binder.prepend(icon('binder'));
binder.title = 'Contents · Ctrl [';
binder.setAttribute('aria-label','Contents');
binder.setAttribute('aria-controls','contents');
viewSwitch.after(binder);
// Reversible single-panel Preview trial. Do not alter the persisted Contents
// preference or its tree/outline/reader implementation. Library, open tabs,
// and Find remain the navigation routes. Outline jumps and read-alongside
// are deliberately unavailable in this trial, but preserved for later.
app.setAttribute('data-single-panel','');
app.classList.add('hide-left');
app.removeAttribute('data-focus-contents');
binder.hidden=true;
by('contents').hidden=true;
by('contents').inert=true;
by('toggle-left').addEventListener('click',event=>{
  event.preventDefault();event.stopImmediatePropagation();
  app.classList.add('hide-left');app.removeAttribute('data-focus-contents');
},true);
const assist = button('Assist', () => by('toggle-right').click(),'astra-assist');
assist.prepend(icon('binder'));assist.querySelector('.astra-icon').classList.add('mirror');
assist.setAttribute('aria-controls','panel');
assist.setAttribute('aria-label','Assist');
assist.title='Assist · Ctrl ]';
const focus = button('Focus', () => focusMode(!app.hasAttribute('data-quiet')), 'astra-focus');
focus.prepend(icon('focus'));
focus.title='Focus (⌘⇧F) · F6 controls · Esc to exit';
actions.append(focus,assist);
// Optional Focus panels use only the existing outer gutters of the actual
// text column. They are fixed-position, never flex items in the writing desk.
let normalPanels=null;
const focusContents=button('Contents',()=>toggleFocusPanel('contents'),'astra-focus-panel-toggle');
focusContents.prepend(icon('binder'));focusContents.id='astra-focus-contents';
focusContents.setAttribute('aria-controls','contents');
const focusAssist=button('Assist',()=>toggleFocusPanel('assist'),'astra-focus-panel-toggle');
focusAssist.prepend(icon('binder'));focusAssist.querySelector('.astra-icon').classList.add('mirror');
focusAssist.id='astra-focus-assist';focusAssist.setAttribute('aria-controls','panel');
tools.prepend(focusContents,focusAssist);
focusContents.hidden=true;
function focusGutters(){
  const bounds=editor.getBoundingClientRect(), frame=app.getBoundingClientRect();
  const scale=Number(editorSheet.style.getPropertyValue('--writing-scale'))||1;
  // CSS translation is in the (possibly zoomed) editor's local pixels.
  // Recover its unshifted bounds before measuring again after resize/zoom.
  const applied=app.hasAttribute('data-focus-assist')?
    (parseFloat(app.style.getPropertyValue('--focus-assist-shift'))||0)*scale:0;
  const left=bounds.left-applied-frame.left, right=frame.right-(bounds.right-applied);
  const swapped=app.classList.contains('swapped');
  const natural=(swapped?left:right)-20; // 8px outer inset, 12px text gap
  const opposite=Math.max(0,(swapped?right:left)-18); // keep opposite text margin
  const capacity=Math.floor(Math.min(268,natural+opposite));
  const available=capacity>=185;
  // Use the actual gutter without moving any text whenever possible. At
  // ordinary Mac widths borrow only the needed space from the opposite gutter.
  const width=available?Math.min(capacity,natural>=185?Math.floor(natural):192):0;
  const shift=available?Math.max(0,width-natural)*(swapped?1:-1)/scale:0;
  return {available,width,shift,drawerPossible:frame.width>=300&&frame.height>=260};
}
function syncFocusPanels(){
  if(app.hidden||!app.hasAttribute('data-quiet'))return;
  const fit=focusGutters();
  const available=fit.available||fit.drawerPossible;
  app.classList.add('hide-left');app.removeAttribute('data-focus-contents');
  if(!available)app.removeAttribute('data-focus-assist');
  const visible=available&&app.hasAttribute('data-focus-assist');
  const drawer=visible&&!fit.available;
  // A narrow window has too little horizontal room to preserve the existing
  // manuscript width. Reserve vertical area instead, and keep its text/caret.
  const restore=drawer!==app.hasAttribute('data-focus-assist-drawer')?savePosition():null;
  app.toggleAttribute('data-focus-assist-drawer',drawer);
  app.classList.toggle('hide-right',!visible);
  app.style.setProperty('--focus-assist-width',fit.width+'px');
  app.style.setProperty('--focus-assist-shift',(visible&&!drawer?fit.shift:0)+'px');
  focusAssist.setAttribute('aria-expanded',String(visible));
  focusAssist.setAttribute('aria-disabled',String(!available));
  focusAssist.title=available?(visible?'Hide ':'Show ')+'Assist in Focus'+(!fit.available?' · below the manuscript':''):'Assist unavailable in this very small window · enlarge it or exit Focus';
  focusAssist.setAttribute('aria-label',focusAssist.title);
  if(restore)requestAnimationFrame(restore);
}
function toggleFocusPanel(name){
  if(!app.hasAttribute('data-quiet') || name!=='assist')return;
  syncFocusPanels();
  const control=focusAssist;
  if(control.getAttribute('aria-disabled')==='true')return;
  const restore=savePosition();
  app.toggleAttribute('data-focus-'+name);
  syncFocusPanels();
  requestAnimationFrame(restore);
}
for(const control of [focusContents,focusAssist])control.addEventListener('mousedown',event=>{if(document.activeElement===editor)event.preventDefault();});
new ResizeObserver(syncFocusPanels).observe(editorViewport);
new ResizeObserver(syncFocusPanels).observe(editor);
window.addEventListener('resize',syncFocusPanels);
let focusRevealTimer;
function revealFocus(){
  if(app.hidden||!app.hasAttribute('data-quiet'))return;
  syncFocusPanels();
  tools.dataset.revealed='';
  clearTimeout(focusRevealTimer);
  focusRevealTimer=setTimeout(()=>{
    if(!tools.matches(':hover')&&!tools.contains(document.activeElement))delete tools.dataset.revealed;
  },2200);
}
document.addEventListener('pointermove',event=>{
  // Reveal from inside the content near the controls, not the native title-bar
  // edge. Keep a generous invisible region without intercepting manuscript input.
  if(event.clientY>=14&&event.clientY<=50&&
      event.clientX>=innerWidth-Math.max(320,tools.offsetWidth+32))revealFocus();
});
tools.addEventListener('pointerleave',()=>{if(!tools.contains(document.activeElement))delete tools.dataset.revealed;});
tools.addEventListener('focusout',()=>requestAnimationFrame(()=>{if(!tools.contains(document.activeElement))delete tools.dataset.revealed;}));
function focusMode(state) {
  if(app.hasAttribute('data-quiet')===state)return;
  const restore=savePosition();
  closeViews();closeDrafts();closeFormat();
  if(state)normalPanels={assist:app.classList.contains('hide-right')};
  app.removeAttribute('data-focus-contents');app.removeAttribute('data-focus-assist');app.removeAttribute('data-focus-assist-drawer');
  app.style.setProperty('--focus-assist-shift','0px');
  if(state){app.classList.add('hide-left','hide-right');}
  else if(normalPanels){
    app.classList.add('hide-left');
    app.classList.toggle('hide-right',normalPanels.assist);
    normalPanels=null;
  }
  app.toggleAttribute('data-quiet',state);
  tools.hidden=!state;
  if(state){
    delete tools.dataset.revealed;
    tools.append(count,status,focus);
    requestAnimationFrame(syncFocusPanels);
  }else{
    actions.insertBefore(focus,assist);
    bottomMeta.prepend(count,status);
    delete tools.dataset.revealed;
    compactPanels();
  }
  focus.lastChild.textContent = state ? 'Exit focus' : 'Focus';
  focus.setAttribute('aria-pressed',String(state));
  editor.focus({preventScroll:true});
  requestAnimationFrame(restore);
}
function panelState() {
  app.classList.add('hide-left');app.removeAttribute('data-focus-contents');
  binder.setAttribute('aria-expanded','false');
  assist.setAttribute('aria-expanded',String(!app.classList.contains('hide-right')));
  const swapped=app.classList.contains('swapped');
  bar.toggleAttribute('data-swapped',swapped);
  assist.querySelector('.astra-icon').classList.toggle('mirror',!swapped);
  focusAssist.querySelector('.astra-icon').classList.toggle('mirror',!swapped);
  by('swap').textContent=swapped?'Move Assist to right':'Move Assist to left';
}
let restoreAssist=null;
by('toggle-right').addEventListener('click',()=>{restoreAssist=savePosition();},true);
by('toggle-right').addEventListener('click',()=>{
  if(app.hasAttribute('data-quiet'))focusMode(false);
  panelState();
  if(restoreAssist)requestAnimationFrame(restoreAssist);
});
let restoreSwap=null;
by('swap').addEventListener('click',()=>{restoreSwap=savePosition();},true);
by('swap').addEventListener('click',()=>{panelState();if(app.hasAttribute('data-quiet'))syncFocusPanels();if(restoreSwap)requestAnimationFrame(restoreSwap);});
panelState();
document.addEventListener('keydown', event => {
  // Another foreground tool (for example Manage tools) may already have
  // consumed Escape on this same document. Do not also exit Focus.
  if (event.defaultPrevented || event.isComposing || app.hidden || document.querySelector('dialog[open],:popover-open') || !findPanel.hidden) return;
  if(event.ctrlKey&&!event.metaKey&&!event.altKey&&event.key==='['){
    event.preventDefault();event.stopImmediatePropagation();
    flash('Contents is paused in this trial. Use the Library in the view menu.');return;
  }
  if(app.hasAttribute('data-quiet')&&event.ctrlKey&&!event.metaKey&&!event.altKey&&event.key===']'){
    event.preventDefault();event.stopImmediatePropagation();revealFocus();toggleFocusPanel('assist');return;
  }
  if (event.key === 'Escape' && app.hasAttribute('data-quiet')) {event.preventDefault();focusMode(false);}
  if ((event.metaKey||event.ctrlKey) && event.shiftKey && event.key.toLowerCase() === 'f') {
    event.preventDefault(); event.stopImmediatePropagation(); focus.click();
  }
  // Tab remains a writing/indent key. F6 explicitly visits the transient controls.
  if(event.key==='F6'&&app.hasAttribute('data-quiet')){
    event.preventDefault();revealFocus();focus.focus({preventScroll:true});
  }
},true);
function compactPanels() {
  if(app.hasAttribute('data-quiet')){syncFocusPanels();return;}
  panelState();
}
compactPanels();
matchMedia('(max-width:1119px)').addEventListener('change',compactPanels);
const contents = by('contents'), story = el('section','astra-story');
const cover = button('', () => lib.browse(storyOf(currentDoc())?.id || activeStory?.id,'stories'),'astra-story-selector');
cover.id='astra-story-selector';
cover.setAttribute('aria-haspopup','dialog');
const storyTitle=el('span','','Story');cover.append(storyTitle,icon('down'));
const tabs = el('div','astra-sections');
const mapTab = button('Story',() => chooseSection(false));
const outlineTab = button('Contents',() => chooseSection(true));
const add = button('',() => lib.browse(currentDoc()?.folder_id,'draft'),'astra-add');
add.append(icon('plus'));
add.title = 'New draft in this folder';
add.setAttribute('aria-label',add.title);
tabs.append(mapTab,outlineTab,add);
const tree = el('div','astra-tree');
story.append(cover,tabs,tree);
contents.prepend(story);
function chooseSection(outline) {
  contents.toggleAttribute('data-headings',outline);
  mapTab.setAttribute('aria-pressed',String(!outline));
  outlineTab.setAttribute('aria-pressed',String(outline));
  tree.hidden = outline;
  by('contents-list').hidden = !outline;
  contentsExtraTabs.hidden = !outline;
}
chooseSection(false);
const folded = new Set(read('astra-folded',[]));
const collator = new Intl.Collator(undefined,{numeric:true,sensitivity:'base'});
const byName = (a,b) => collator.compare(a.name || label(a),b.name || label(b));
const folders = id => folderState.folders.filter(f => !f.trash_root && f.parent === id).sort(byName);
function renderStory() {
  const doc = currentDoc();
  storyTitle.textContent=activeStory?.name || 'Story';
  cover.title='Open another story · '+storyTitle.textContent;
  cover.setAttribute('aria-label',cover.title);
  if (!doc) return;
  const root = branch(doc)[0]||lib.root(activeStory?.id), storyRoot = storyOf(doc);
  const id = root?.id || '';
  add.title='New draft in '+(doc.folder || activeStory?.name || 'Unfiled');
  add.setAttribute('aria-label',add.title);
  cover.dataset.root=id;
  storyTitle.textContent=activeStory?.name || root?.name || 'Unfiled';
  cover.title='Open another story · '+storyTitle.textContent;
  cover.setAttribute('aria-label',cover.title);
  if (storyRoot) store.set('astra-last-'+storyRoot.id,doc.id);
  const top = tree.scrollTop;
  tree.replaceChildren();
  function level(parent, target) {
    for (const f of folders(parent)) {
      const group = el('div','astra-group');
      const head = el('div','astra-fold');
      const title = button('', () => {
        if (folded.has(f.id)) folded.delete(f.id); else folded.add(f.id);
        store.set('astra-folded',JSON.stringify([...folded]));
        update();
      });
      const parts = f.name.match(/^(chapter|scene|part)\s+(\d+)\s*[-—–:]\s*(.+)/i);
      title.append(icon('down'));
      const text = el('span');
      if (parts) text.append(el('small','',parts[1]+' '+parts[2]));
      text.append(document.createTextNode(parts?.[3] || f.name));
      title.append(text);
      title.title = f.name;
      const browse = button('…',() => lib.browse(f.id));
      browse.title = 'Open folder · '+f.name;
      browse.setAttribute('aria-label',browse.title);
      head.append(title,browse);
      const nested = el('div','astra-nested');
      function update() {
        nested.hidden = folded.has(f.id);
        title.setAttribute('aria-expanded',String(!nested.hidden));
      }
      update();
      group.append(head,nested);
      target.append(group);
      level(f.id,nested);
    }
    for (const item of libraryDocs.filter(d => (d.folder_id || null) === parent).sort(byName)) {
      const row = button(label(item), async () => {
        await activate(item.id);
        if (draft?.id === item.id) compactPanels();
      },'astra-doc');
      row.title = (item.reference?'Reference note · ':'')+label(item);
      row.prepend(icon(item.reference?'feather':'page'));
      row.dataset.id = item.id;
      if (item.id === draft?.id) row.setAttribute('aria-current','page');
      const pair = el('div','astra-pair');
      pair.append(row);
      if (item.id !== draft?.id) {
        const read = button('',() => alongside(item),'astra-peek');
        read.title = 'Read alongside · '+label(item);
        read.setAttribute('aria-label',read.title);
        read.append(icon('book'));
        pair.append(read);
      }
      target.append(pair);
    }
    if (!target.childElementCount) target.append(button('+ Add draft',() => lib.browse(parent,'draft'),'astra-doc'));
  }
  if(root){
    level(root.id,tree);
    const loose=libraryDocs.filter(item=>!item.folder_id);
    if(loose.length){
      tree.append(el('small','astra-loose','Unfiled'));
      for(const item of loose)tree.append(button(label(item),()=>activate(item.id),'astra-doc'));
    }
  }
  else {
    tree.append(button('Browse library',()=>lib.browse(null),'astra-doc'));
    if (!doc.folder_id) for (const item of libraryDocs.filter(d=>!d.folder_id)) {
      tree.append(button(label(item),()=>activate(item.id),'astra-doc'));
    }
  }
  tree.scrollTop = top;
}
window.addEventListener('astra-index',renderStory);
window.addEventListener('astra-open',() => {
  for (const f of branch(currentDoc())) folded.delete(f.id);
  renderStory();
  tree.querySelector('[aria-current]')?.scrollIntoView({block:'nearest'});
});
// A local selection inspector reflects the real provider state without requesting suggestions.
const inspector = el('div','astra-inspector');
const excerpt = el('blockquote');
const stats = el('p');
const aiState=el('small','','Off');
function reflectAIState(){
  if(isolatedTestProfile){
    aiState.textContent='Off';
    aiState.title='Providers are disabled in this isolated preview. Your text stays in this workspace.';
  }else if(!networkPolicyReady){
    aiState.textContent='Off';aiState.title='Network status has not been verified.';
  }else if(aiIntegration==='local'){
    aiState.textContent='Local';
    aiState.title=by('local-ai-status').textContent||'Connect the chosen model in Settings → AI integration.';
  }else if(aiIntegration==='gemini'&&cloudSessionConsent&&!secureLocal){
    aiState.textContent='Cloud';
    aiState.title=geminiConnectionLabel()+'. Only tool requests send the selected writing and nearby context to Google.';
  }else{
    aiState.textContent='Off';aiState.title='Select a provider in Settings → AI integration.';
  }
}
reflectAIState();
window.addEventListener('astra-ai-state',reflectAIState);
inspector.append(aiState,excerpt,stats);
by('mode-title').before(inspector);
const more = by('more-suggestions');
more.textContent = 'Manage tools';
by('panel').append(more);
function selectionInfo() {
  if (app.classList.contains('hide-right') || !reader.hidden || app.hidden) return;
  const range = readEditorRange();
  const text = range && range[0] !== range[1] ? plainInline(readEditor().text.slice(...range)).trim() : '';
  excerpt.textContent = text ? '“'+text.slice(0,160)+(text.length>160?'…':'')+'”' : 'Select text';
  const words=(text.match(/\S+/g)||[]).length,chars=[...text].length;
  stats.textContent = text ? words+(words===1?' word':' words')+'  ·  '+chars+(chars===1?' character':' characters') : '';
}
document.addEventListener('selectionchange',selectionInfo);
by('toggle-right').addEventListener('click',selectionInfo);
window.addEventListener('astra-open',selectionInfo);
// One export entry point, scoped to the foreground document.
const exportDialog = el('dialog','astra-export-dialog');
exportDialog.id='astra-export-dialog';
exportDialog.setAttribute('aria-label','Export draft');
card.before(exportDialog);
exportDialog.append(card);
exportDialog.addEventListener('cancel',event=>{event.preventDefault();closeExportCard();});
const exportError=el('p','status');
exportError.id='astra-export-error';
exportError.setAttribute('role','alert');
card.querySelector('.row').before(exportError);
exportDialog.addEventListener('close',()=>{exportError.textContent='';});
const quickExport=button('Use writing layout',()=>{closeExportCard();by('export').click();});
quickExport.title='Download .docx with the formatting in the editor';
card.querySelector('.row').prepend(quickExport);
for(const trigger of [by('writing-manuscript'),by('export')])trigger.addEventListener('click',event=>{
  if(pendingRecovery||conflict){
    event.stopImmediatePropagation();event.preventDefault();
    flash('Resolve recovery or save both copies before exporting.');
  }
},true);
// Normal export uses only the current writing layout. The specialized
// submission form and its personal-data settings remain dormant in source;
// this path neither loads nor saves those settings.
const plainWord=el('section','astra-plain-word');
plainWord.id='astra-word-export';plainWord.hidden=true;
const wordHeading=el('h2','','Export Word'),wordFilename=el('p','status');
let wordDraftId=null;
const wordActions=el('div','dialog-actions');
const wordCancel=button('Cancel',()=>exportDialog.close());
const wordDownload=button('Download .docx',()=>{
  if(!draft || draft.id!==wordDraftId){exportDialog.close();flash('The draft changed. Reopen Export Word.');return;}
  exportDialog.close();
  by('export').click();
},'primary');
wordDownload.id='astra-word-export-download';
wordActions.append(wordCancel,wordDownload);
plainWord.append(wordHeading,wordFilename,wordActions);exportDialog.append(plainWord);
exportDialog.addEventListener('close',()=>{plainWord.hidden=true;wordDraftId=null;});
by('writing-manuscript').addEventListener('click',event=>{
  event.stopImmediatePropagation();event.preventDefault();
  if(!draft || app.hidden)return;
  closeActionMenus();
  wordDraftId=draft.id;
  wordFilename.textContent=(titleInput.value.trim()||'Untitled')+'.docx · current writing layout';
  card.hidden=true;plainWord.hidden=false;
  if(!exportDialog.open)exportDialog.showModal();
  wordDownload.focus();
},true);
by('fullscreen').hidden=true;
by('writing-manuscript').textContent='Export Word…';
const revealDraft=button('Show in Library',async()=>{
  closeActionMenus();
  const id=draft?.id;
  if(id && await save() && draft?.id===id && !app.hidden)await lib.revealDraft();
});
by('link-draft').before(revealDraft);
// One File surface, with duplicate draft-opening/export/Library entries
// removed from view, not from the underlying commands or native shortcuts.
for(const node of by('file-menu').querySelectorAll('label[for="draft"],#draft,#save-now,h2,p.status,.file-library-tools,[popovertarget="export-menu"]'))node.hidden=true;
for(const dd of by('help-body').querySelectorAll('dd')){
  if(dd.textContent.includes('For submission settings, open')){
    dd.textContent='File → Export Word… downloads a separate .docx with the current writing layout. A copy is also kept inside this story’s local exports. An export is a point-in-time copy; later edits do not change it.';
  }else if(dd.textContent.includes('File → Save now')){
    dd.textContent='Proseform autosaves after a short pause while you type. Use ⌘S to save immediately. Local saves and independent backups are separate; this preview keeps fictional writing separate from Daily.';
  }
}
const voiceTools=by('voice-tools'), voiceTrigger=document.querySelector('[popovertarget="voice-tools"]');
function positionVoiceTools(){
  if(!voiceTools.matches(':popover-open'))return;
  const box=voiceTrigger.getBoundingClientRect();
  voiceTools.style.left=Math.max(8,Math.min(box.left+(box.width-voiceTools.offsetWidth)/2,innerWidth-voiceTools.offsetWidth-8))+'px';
  voiceTools.style.top=Math.max(8,box.top-voiceTools.offsetHeight-7)+'px';
}
voiceTools.addEventListener('toggle',positionVoiceTools);
window.addEventListener('resize',positionVoiceTools);
by('toggle-right').hidden=true;
by('suggestion-grip').setAttribute('aria-label','Visible suggestion tools');
by('open-docs').textContent = 'Library';
by('open-docs').hidden = true;
by('navigate-pages').hidden = true;

by('vision-view').querySelector('.vision-header').append(visionThemeBar);
by('vision-focus').open=true;
by('vision-focus').querySelector('summary').hidden=true;
by('vision-focus').querySelector('.vision-section-heading').hidden=true;
by('focus-motion').hidden=false;
by('vision-focus').setAttribute('role','tabpanel');
by('vision-focus').setAttribute('aria-labelledby','vision-visual-tab');
by('vision-visual-tab').hidden=false;
by('vision-focus').before(by('vision-view').querySelector('.vision-tabs'));
chooseVisionTab(0);
// Images already has a visible selected tab, so avoid repeating it as a heading.
by('vision-images-panel').querySelector('.vision-collection-header h2').hidden=true;
// Remove only truly redundant passive copy, not live status or safety guidance.
for(const node of [by('zoom-menu').querySelector('p.status'),
    ...[...by('docs-library').querySelectorAll(':scope > p.status')].filter(p=>p.textContent.trim()==='Click a doc to open it.')]){
  if(node)node.hidden=true;
}
visionQuick.hidden=true;
// The public demo uses neutral geometric sample badges, not awarded items.
// It deliberately never reads or modifies the achievement ledger or triggers.
const collection=window.__ASTRA_COLLECTION__;
if((isolatedTestProfile||workspaceProjectMode&&activeStory?.demo===true) && collection?.preview_only && Array.isArray(collection.entries)){
  const preview=el('section','astra-collection-preview');preview.id='astra-collection-preview';
  const heading=el('div','astra-collection-heading');
  const copy=el('div','');
  copy.append(el('small','',isolatedTestProfile?'Review only · all designs shown':'Fictional demo · all designs shown, not earned'));
  heading.append(copy,el('span','astra-collection-design-count',collection.entries.length+' designs'));
  const gallery=el('div','astra-collection-grid');
  const detail=el('dialog','proseform-dialog astra-collection-detail');
  detail.id='astra-collection-detail';detail.setAttribute('aria-labelledby','astra-collection-detail-title');
  const detailHeader=el('header','astra-collection-heading'), detailTitle=el('h2','','');
  detailTitle.id='astra-collection-detail-title';
  const dismiss=button('Close',()=>detail.close());
  const detailImage=el('img',''),detailMeta=el('p','status'),detailGoal=el('p','');
  detailHeader.append(detailTitle,dismiss);detail.append(detailHeader,detailImage,detailMeta,detailGoal);
  document.body.append(detail);
  for(const item of collection.entries){
    const card=button('',()=>{
      detailTitle.textContent=item.name;
      detailImage.src=item.image;detailImage.alt=item.name+' · '+item.habitat;
      detailMeta.textContent='Geometric sample badge · '+item.habitat+' · collection preview';
      detailGoal.textContent='Proposed milestone: '+item.milestone+' (not earned)';
      detail.showModal();
    },'astra-collection-card');
    card.dataset.collectionId=item.id;
    card.title=item.name+' · '+item.milestone+' (proposed)';
    card.setAttribute('aria-label',item.name+' · proposed milestone: '+item.milestone+' · preview only');
    const img=el('img','');img.src=item.image;img.alt='';img.loading='lazy';
    const info=el('span','astra-collection-card-info');
    info.append(el('strong','',item.name),el('small','',item.milestone));
    card.append(img,info);gallery.append(card);
  }
  preview.append(heading,gallery);
  const awards=by('vision-awards'), actualSummary=by('awards-summary');
  awards.dataset.collectionReview='';
  actualSummary.hidden=true;
  const body=awards.querySelector('.awards-body'),goals=by('awards-goals');
  // Keep genuine progress and completion controls with Goals, not a second
  // gallery. Opening any display card never touches the earned ledger.
  by('awards-grid').hidden=true;
  by('awards-empty').hidden=true;
  body.querySelector(':scope > p.status').hidden=true;
  const reflectEarned=()=>{goals.querySelector('summary').textContent='Progress · '+actualSummary.textContent.replace('Awards · ','')+' earned';};
  reflectEarned();
  new MutationObserver(reflectEarned).observe(actualSummary,{childList:true,characterData:true,subtree:true});
  goals.append(by('awards-chapter-count').closest('.awards-chapters'));
  awards.insertBefore(preview,body);
}
const generate=by('vision-image-prompt');
if(isolatedTestProfile){
  generate.disabled=true;generate.textContent='Generate image · off';generate.title='Image providers are disabled in this review.';
  document.querySelector('[name="ai-integration"][value="local"]').disabled=true;
  by('secure-local').disabled=true;
  by('ai-integration-menu').prepend(el('p','status','Astra preview · Providers and credentials are disabled.'));
}
by('vision-new').classList.add('primary');
by('help-body').before(el('p','status',(isolatedTestProfile?'Proseform Preview':'Proseform V2')+' · Use Library and Stories for filing and story switching, ⌘K for drafts, and ⌘F for text within the current draft. Contents outline and Read alongside remain paused. Assist is the optional writing panel; the bottom word count opens Draft session goal.'+(isolatedTestProfile?' External services are off in this review.':' AI starts off. Choose a provider in Settings → AI integration.')));
for(const dt of by('shortcuts').querySelectorAll('dt')){
  if(dt.textContent.includes('⌃[')){dt.textContent='⌃]';dt.nextElementSibling.textContent='Show or hide Assist (in Focus when there is room)';}
}
for(const dd of by('help-body').querySelectorAll('dd')){
  if(dd.textContent.includes('The left Contents panel navigates headings')){
    dd.textContent='Use the bottom toolbar for formatting, undo and redo. Assist is the only optional writing panel in this trial. Highlight text when a tool needs a passage. Review suggestions before applying them.';
  }else if(dd.textContent.includes('Each open tab has a document section in Contents')){
    dd.textContent='Use the draft title control to reveal open tabs, or Library and ⌘K to locate a draft. Drag the dotted tab grip or use Alt+Shift+Left/Right to reorder open tabs. ⌘F finds and replaces text; ⌘Z undoes. Heading-outline jumps and Read alongside are deferred during this trial.';
  }else if(dd.textContent.includes('Writing goal at the bottom of Contents')){
    dd.textContent='Drafts save automatically. Use the bottom word count for Draft session goal, pages and last save time. Settings has the separate Story daily goal. A browser recovery copy protects unfinished saves; File → Versions shows saved versions. Trash and Undo merge remain available in the Library and draft tools.';
  }
}
by('help-body').before(el('p','status','Vision Board: add or paste local images, choose a Storyboard card or Timeline event, and save the link. Timeline links use the original saved image, not a second stored copy. Older notes and media links remain under Older references.'+(isolatedTestProfile?' Image generation is off in this preview.':'')));
by('help-body').before(el('p','status','Focus visuals are silent, optional, and respect your reduced-motion setting.'));
by('help-body').before(el('p','status','Storyboard: add a note or link the active draft using File → Add to Storyboard. Timeline: select an event to edit below the chart, or use New event. Done saves. Cancel, Escape or clicking outside closes an untouched event; uncommitted changes require confirmation to discard. While editing, unsaved changes are kept in browser recovery.'));
by('pfd-setup').title='Local storage, default import folder and advanced filing recovery';
by('pfd-classic').hidden=true; // Storage carries the remaining distinct Library actions.
by('folder-default').parentElement.hidden=true; // Same preference already in Storage.
// The legacy dialog is retained only for advanced filing/recovery. Common
// create/rename/move/trash/import actions already live in the main Library.
by('docs-heading').textContent='Advanced filing & recovery';
by('docs-drive-view').textContent='Return to Library';
for(const id of ['docs-new','docs-import','folder-create','folder-rename','folder-move','folder-trash'])by(id).hidden=true;
by('folder-name').parentElement.hidden=true;
by('help-body').before(el('p','status','Library: New offers chapters, scenes, drafts, reference notes and import. Search covers the current story. Single-click selects; double-click or Enter opens; right-click or ⋮ shows file actions. Reference notes are excluded from manuscript totals. Storage includes default import and advanced filing/recovery. Trash restores deleted items.'+(publicSourceMode?' Local ZIP backups and Word exports are available; cloud copies are not included.':isolatedTestProfile?' Manual ZIP, Drive and Finder are disabled in this isolated preview.':' Word mirror is optional and one-way; reference notes can be included unless marked Local only. Writes remain local and mirroring does not verify external upload.')));
if(projectMirror){
  by('secure-local-mirror-help').textContent='Secure Local pauses Proseform’s one-way mirror writes. Existing synced copies and pending external client uploads remain outside Proseform’s control. Leaving Secure Local does not enable a never-enabled mirror; a previously enabled mirror may resume. Model choice and mirror enablement are separate.';
  const dialog=by('mirror-settings-dialog'), body=dialog.querySelector('.mirror-settings-body'), actions=dialog.querySelector('.dialog-actions');
  dialog.querySelector('h2').textContent='Word mirror';
  body.querySelector(':scope > p').textContent='One-way copies of this story. Your local Proseform drafts remain authoritative.';
  by('mirror-root').closest('label').firstChild.nodeValue='Existing mirror workspace folder';
  by('mirror-root').placeholder='Choose existing Proseform Writing Mirror - Workspace';
  by('mirror-create-root').closest('label').hidden=true;
  by('mirror-create-root').checked=true;
  by('mirror-preview').textContent='Preview destination';
  by('mirror-confirm').textContent='Use destination · leave off';
  const note=body.querySelector(':scope > p.status:last-child');
  if(note){note.textContent='Choose an existing Proseform Writing Mirror - Workspace folder. Each story has its own subfolder.';by('mirror-preview').before(note);}
  body.prepend(by('drive-mirror-status'));
  actions.append(by('drive-mirror-toggle'));
  by('drive-mirror-toggle').title='Explicitly enable or pause the reviewed one-way mirror';
  by('mirror-settings').hidden=true;
  mirrorControls();
}
by('pfd-setup').setAttribute('aria-label','Storage');
by('pfd-switch-story').setAttribute('aria-label','Open another story');
const assemble=el('button','astra-assemble','Assemble manuscript');
assemble.id='pfd-assemble';assemble.type='button';assemble.disabled=true;
assemble.title='Coming later · export selected scenes and chapters in order without changing the originals';
assemble.setAttribute('aria-label','Assemble manuscript (coming later)');
by('pfd-switch-story').before(assemble);

by('pfd-search-options').hidden=true; // Search is already story-scoped; no filter menu.
by('daily-goal-setting').parentElement.firstChild.nodeValue='Story daily goal (0 = off)';
document.querySelector('label[for="goal-amount"]').textContent='Draft session goal';
goalMenu.setAttribute('aria-label','Draft session goal');

const library = by('pf-drive');
const libraryBrand=library.querySelector('.pfd-brand');
const returnToWriting=by('pfd-close');
// Keep the original button/close hook for internal compatibility; the shared
// workspace switcher already has an accessible Write destination.
returnToWriting.hidden=true;
by('pfd-info').hidden=true;
libraryBrand.replaceChildren();
const brand=bar.querySelector('.astra-brand');
// The modal makes the rest of the page inert. Move the actual controls,
// including the popover, so both keyboard and pointer use the same routes.
new MutationObserver(()=>{
  closeViews();
  if(library.open){
    libraryBrand.append(brand,viewSwitch);
    library.append(nav);
    reflectSwitch('library');
  }else{
    binder.before(brand,viewSwitch);
    document.body.append(nav);
    reflectSwitch(document.body.dataset.page);
  }
}).observe(library,{attributes:true,attributeFilter:['open']});
// The active story is named in the sidebar. The single contextual
// breadcrumb and the existing New menu own filing and creation; no second
// project title or row of duplicate shortcuts is inserted in the main pane.

// Read a saved sibling beside the draft without switching editor hosts.
// A reference is a disposable snapshot. It cannot submit an edit or cross stories.
const reader = el('section','astra-reader');
reader.hidden = true;
by('panel').after(reader);
let readerTicket = 0;
function closeReader(collapse=true) {
  ++readerTicket;
  reader.hidden=true;
  reader.replaceChildren();
  by('panel').hidden=false;
  if (collapse && !app.classList.contains('hide-right')) by('toggle-right').click();
  assist.setAttribute('aria-expanded',String(!app.classList.contains('hide-right')));
  selectionInfo();
}
async function alongside(item) {
  const ticket=++readerTicket;
  const id=draft?.id;
  try {
    const other=await apiJSON('/api/drafts/'+item.id);
    if (ticket!==readerTicket || id!==draft?.id || app.hidden || document.querySelector('dialog[open]')) return;
    const header=el('div','astra-reader-head');
    const dismiss=button('×',()=>closeReader());
    dismiss.setAttribute('aria-label','Close reference');
    header.append(icon('book'),el('small','','Saved reference'),dismiss);
    const body=el('div','astra-reader-body');
    body.tabIndex=0;
    body.append(el('h2','',other.title),el('p','',plainInline(other.text)||'Empty draft'));
    const open=button('Open for editing',()=>activate(item.id));
    reader.replaceChildren(header,body,open);
    by('panel').hidden=true;
    reader.hidden=false;
    if (app.classList.contains('hide-right')) by('toggle-right').click();
    assist.setAttribute('aria-expanded','true');
    editor.focus({preventScroll:true});
  } catch (error) { flash(error.message || 'Could not open that reference.'); }
}
window.addEventListener('astra-open',()=>{ if (!reader.hidden) closeReader(); });
by('toggle-right').addEventListener('click',()=>{
  if(app.classList.contains('hide-right') && !reader.hidden) closeReader(false);
});
for(const item of [assist,focus,binder,quick,viewSwitch,draftSwitch,...nav.querySelectorAll('[data-page]')]) {
  item.addEventListener('mousedown',event=>{if(document.activeElement===editor)event.preventDefault();});
}
})();
