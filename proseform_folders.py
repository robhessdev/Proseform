"""Persistent author-controlled folder tree. Folder edits never rewrite prose.

Legacy labels are resolved through stable aliases; removed folders retain
recoverable records and redirect their documents to an explicit destination.
One atomic metadata write publishes a whole subtree operation.
"""
import copy
import hashlib
import json
import re
import time
import unicodedata
import uuid
from pathlib import Path

from proseform_store import DraftConflict, _write_atomic

MAX_DEPTH = 12
MAX_FOLDERS = 2000


def folder_name(value):
    if not isinstance(value, str):
        raise ValueError('Enter a folder name.')
    value = unicodedata.normalize('NFC', value).strip()
    if (not value or len(value) > 120 or value in {'.', '..'} or value.endswith(('.', ' '))
            or re.search(r'[\\/:*?"<>\x00-\x1f\x7f]', value)):
        raise ValueError('Use a folder name of 1–120 characters without slashes or reserved characters.')
    return value


def folder_parts(value, *, max_depth=MAX_DEPTH):
    if not isinstance(value, str) or len(value) > 1000 or value.startswith(('/', '\\')):
        raise ValueError('Choose a relative folder path under 1,000 characters.')
    if not value.strip():
        return []
    # Old versions displayed backslashes as nested paths in their mirror.
    parts = value.replace('\\', '/').split('/')
    if len(parts) > max_depth:
        raise ValueError('Use at most twelve nested folders.')
    return [folder_name(part) for part in parts]


class FolderTree:
    def __init__(self, drafts):
        self.drafts = drafts
        self.file = drafts.folder / 'folders.json'
        self.operations = drafts.folder / 'folder-operations'

    def initialize_template(self):
        from proseform_template import FOLDER_PATHS,DEFAULT_PATH,TRASH_PATH
        state=self.load()
        if self.file.exists() or state['nodes']:raise ValueError('Only a new library can receive the initial template.')
        for path in FOLDER_PATHS:self._ensure_path(state,folder_parts(path))
        state['default_id']=state['aliases'][DEFAULT_PATH.casefold()]
        state['trash_id']=state['aliases'][TRASH_PATH.casefold()]
        state['nodes'][state['trash_id']]['trash_root']=True
        state['template']='approved-2026-12-16'
        _write_atomic(self.file,json.dumps(state,ensure_ascii=False))

    @staticmethod
    def trashed_ancestor(state,key):
        seen=set()
        while key is not None and key in state['nodes']:
            if key in seen:raise ValueError('Folder hierarchy contains a cycle.')
            seen.add(key);node=state['nodes'][key]
            if node.get('trashed_at') is not None:return key
            key=node['parent']
        return None

    def trash_path(self,state=None):
        state=self.load() if state is None else state
        key=state.get('trash_id')
        return self.path(state,key) if key in state['nodes'] else 'Trash'

    def _ensure_trash(self,state):
        key=state.get('trash_id')
        if key not in state['nodes']:
            parent=next((ident for ident,n in state['nodes'].items() if not n.get('removed') and
                         not self.trashed_ancestor(state,ident) and n['name'] in ('990 | System','System')),None)
            if parent is None:parent=next((ident for ident,n in state['nodes'].items() if not n.get('removed') and
                                         not self.trashed_ancestor(state,ident) and n['name'] in ('890 | Archive','Archive')),None)
            parts=folder_parts(self.path(state,parent))+['Trash']
            key=self._ensure_path(state,parts);state['trash_id']=key
            state['nodes'][key]['trash_root']=True
        return key

    def ensure_trash(self):
        with self.drafts.lock:
            state=self.load();before=self._digest(state);key=self._ensure_trash(state)
            if before!=self._digest(state):
                state['revision']+=1;_write_atomic(self.file,json.dumps(state,ensure_ascii=False))
            return key

    @staticmethod
    def active_id(state, folder_id):
        seen = set()
        while folder_id is not None:
            if folder_id in seen or folder_id not in state['nodes']:
                raise ValueError('Folder metadata is inconsistent. Preserve the library and restore its folder metadata.')
            seen.add(folder_id)
            node = state['nodes'][folder_id]
            if not node.get('removed'):
                return folder_id
            folder_id = node['redirect']
        return None

    @classmethod
    def path(cls, state, folder_id):
        folder_id = cls.active_id(state, folder_id)
        names, seen = [], set()
        while folder_id is not None:
            if folder_id in seen or len(names) >= MAX_DEPTH:
                raise ValueError('Folder hierarchy contains a cycle or is too deep.')
            seen.add(folder_id)
            node = state['nodes'][folder_id]
            names.insert(0, node['name'])
            folder_id = node['parent']
        return '/'.join(names)

    @staticmethod
    def _digest(state):
        return hashlib.sha256(json.dumps(state,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

    def _raw_documents(self,warnings=None):
        for area in ('drafts', 'trash'):
            for path in sorted((self.drafts.folder/area).glob('*.json')):
                if path.is_symlink():
                    raise ValueError('A document is a symbolic link. Preserve and review the library before filing.')
                try:
                    doc=self.drafts._record(path)
                except (OSError,ValueError):
                    if warnings is not None:
                        from proseform_store import DOCUMENT_WARNING
                        warnings.append(DOCUMENT_WARNING)
                    continue
                yield doc

    def load(self):
        with self.drafts.lock:
            return self._load()

    def _load(self):
        if self.file.is_symlink():
            raise ValueError('Folder metadata cannot be a symbolic link.')
        try:
            state = json.loads(self.file.read_text())
        except FileNotFoundError:
            state = {'format':1,'revision':0,'nodes':{},'aliases':{},'legacy':{},'default_id':None}
        if state.get('format') != 1:
            raise ValueError('This folder metadata needs a compatible Proseform version.')
        warnings = []
        state.setdefault('legacy',{})
        for doc in self._raw_documents(warnings):
            anchor=doc['folder_id'] if 'folder_id' in doc else state['legacy'].get(doc['id'])
            if anchor in state['nodes']:
                continue
            if doc.get('folder_id') and self.file.exists():
                raise ValueError('A document references missing folder metadata. Preserve the library before restoring its folders.')
            label = doc.get('folder','')
            try:
                parts = folder_parts(label)
                if parts:
                    state['legacy'][doc['id']]=self._ensure_path(state,parts)
            except ValueError:
                warnings.append('A legacy folder label needs explicit refiling; its document and original label are preserved.')
        for folder_id in state['nodes']:
            self.path(state,folder_id)
        if len(state['nodes']) > MAX_FOLDERS:
            raise ValueError('The library holds too many folder records.')
        self.warnings = list(dict.fromkeys(warnings))
        return state

    def _ensure_path(self,state,parts):
        parent = None
        for depth,name in enumerate(parts):
            label = '/'.join(parts[:depth+1])
            alias = label.casefold()
            folder_id = next((key for key,node in state['nodes'].items()
                                  if not node.get('removed') and not self.trashed_ancestor(state,key) and node['parent']==parent
                                  and node['name'].casefold()==name.casefold()),None)
            if folder_id is None:
                folder_id = state['aliases'].get(alias)
                if folder_id is not None and self.trashed_ancestor(state,folder_id):folder_id=None
            if folder_id is None:
                if len(state['nodes']) >= MAX_FOLDERS:
                    raise ValueError('Use fewer than 2,000 folder records.')
                folder_id = hashlib.sha256(('legacy:'+alias).encode()).hexdigest()[:12]
                counter=0
                while folder_id in state['nodes']:
                    counter+=1
                    folder_id=hashlib.sha256(('legacy:'+alias+':'+str(counter)).encode()).hexdigest()[:12]
                state['nodes'][folder_id] = {'id':folder_id,'name':name,'parent':parent}
            state['aliases'][alias] = folder_id
            parent = self.active_id(state,folder_id)
        return parent

    def location(self,doc,state=None):
        state = self.load() if state is None else state
        anchor = doc['folder_id'] if 'folder_id' in doc else state['legacy'].get(doc['id'])
        if anchor not in state['nodes']:
            label = doc.get('folder','')
            try:
                parts = folder_parts(label)
                anchor = self._ensure_path(state,parts) if parts else None
            except ValueError:
                return {'folder':label,'folder_id':None,'folder_anchor':None,'local_only':bool(doc.get('local_only'))}
        return {'folder':self.path(state,anchor),'folder_id':self.active_id(state,anchor),
                'folder_anchor':anchor,'local_only':bool(doc.get('local_only'))}

    def public(self,state=None):
        with self.drafts.lock:
            state = self.load() if state is None else state
            folders = [{**node,'path':self.path(state,key)} for key,node in state['nodes'].items()
                       if not node.get('removed') and not self.trashed_ancestor(state,key)]
            trash_folders=[{**node,'original_path':self.path(state,key),
                            'path':self.trash_path(state)+'/'+self.path(state,key)}
                           for key,node in state['nodes'].items() if not node.get('removed') and node.get('trashed_at') is not None]
            recoveries = []
            if self.operations.is_symlink():raise ValueError('Folder recovery cannot be a symbolic link.')
            for path in sorted(self.operations.glob('*.json'),reverse=True):
                if path.is_symlink():raise ValueError('A folder recovery record is a symbolic link; it was preserved.')
                record=json.loads(path.read_text())
                recoveries.append({'id':path.stem,'action':record['action'],'at':record['at']})
            recoveries.sort(key=lambda record:record['at'],reverse=True)
            return {'revision':state['revision'],'folders':sorted(folders,key=lambda n:n['path'].casefold()),
                    'default_id':None if self.trashed_ancestor(state,state['default_id']) else self.active_id(state,state['default_id']),
                    'trash_folders':sorted(trash_folders,key=lambda n:n['original_path'].casefold()),
                    'trash_path':self.trash_path(state),'recoveries':recoveries[:30],
                    'warnings':getattr(self,'warnings',[])}

    def change(self,data):
        with self.drafts.lock:
            before = self.load()
            if type(data.get('revision')) is not int or data['revision'] != before['revision']:
                raise DraftConflict('The folder tree changed. Review it before filing.')
            state = copy.deepcopy(before)
            action = data.get('action')
            if action in {'trash','untrash'}:
                key=data.get('id')
                if key not in state['nodes'] or state['nodes'][key].get('removed'):raise ValueError('Choose a saved folder.')
                node=state['nodes'][key]
                if action=='trash':
                    self._parent(state,key,allow_root=False)
                    if data.get('confirm') is not True:raise ValueError('Confirm moving this folder and its contents to Trash.')
                    trash=self._ensure_trash(state)
                    if key==trash or self.path(state,trash).startswith(self.path(state,key)+'/'):
                        raise ValueError('The Trash folder and its containing system folder must remain available.')
                    node['trashed_at']=time.time()
                    node['trash_origin']={'parent':node['parent'],'name':node['name'],'path':self.path(state,key)}
                else:
                    if node.get('trashed_at') is None:raise ValueError('This folder is not in Trash.')
                    if self.trashed_ancestor(state,node['parent']):raise ValueError('Restore the containing folder first.')
                    self._unique(state,node['parent'],node['name'],exclude=key)
                    node.pop('trashed_at')
            elif action == 'restore':
                token=data.get('token')
                if not isinstance(token,str) or not re.fullmatch(r'[0-9a-f]{12}',token):
                    raise ValueError('Choose a saved folder operation.')
                recovery=self.operations/(token+'.json')
                if recovery.is_symlink() or self.operations.is_symlink():raise ValueError('Folder recovery cannot be a symbolic link.')
                record=json.loads(recovery.read_text())
                if record['after'] != self._digest(before):
                    raise DraftConflict('Later folder operations exist. Review those before restoring this operation.')
                state=record['before']
                if any(doc.get('folder_id') and doc['folder_id'] not in state['nodes']
                       for doc in self._raw_documents()):
                    raise DraftConflict('Documents now use the new folder. Refile them before undoing its creation.')
            elif action == 'create':
                parent=self._parent(state,data.get('parent'))
                name=folder_name(data.get('name'))
                self._unique(state,parent,name)
                key=uuid.uuid4().hex[:12]
                state['nodes'][key]={'id':key,'name':name,'parent':parent}
            elif action in {'rename','move','remove','default'}:
                key=data.get('id')
                if action == 'default' and key is None:
                    state['default_id']=None
                else:
                    self._parent(state,key,allow_root=False)
                    node=state['nodes'][key]
                    if action == 'default':
                        state['default_id']=key
                    elif action in {'rename','move'}:
                        name=folder_name(data.get('name')) if action=='rename' else node['name']
                        parent=node['parent'] if action=='rename' else self._parent(state,data.get('parent'))
                        self._unique(state,parent,name,exclude=key)
                        node.update(name=name,parent=parent)
                    else:
                        prefix=self.path(state,key)
                        subtree={ident for ident,n in state['nodes'].items() if not n.get('removed') and
                                 (ident==key or self.path(state,ident).startswith(prefix+'/'))}
                        destination=self._parent(state,data.get('destination'))
                        if destination in subtree:
                            raise ValueError('Choose a destination outside the removed folder.')
                        affected=[doc for doc in self._raw_documents() if self.location(doc,state)['folder_id'] in subtree]
                        if (affected or len(subtree)>1) and data.get('confirm') is not True:
                            raise ValueError('Confirm the destination for all documents and subfolders before removing this folder.')
                        for ident in subtree:state['nodes'][ident].update(removed=True,redirect=destination)
                        if self.active_id(before,state['default_id']) in subtree:state['default_id']=destination
            else:
                raise ValueError('Choose a folder action.')
            # Validate the complete proposed hierarchy before any write.
            for ident in state['nodes']:
                if len(self.path(state,ident))>1000:raise ValueError('Use a folder path under 1,000 characters.')
            trash=state.get('trash_id')
            if trash in state['nodes']:
                if state['nodes'][trash].get('removed') or self.trashed_ancestor(state,trash):
                    raise ValueError('Keep the recoverable Trash folder available.')
            if len(state['nodes'])>MAX_FOLDERS:raise ValueError('Use fewer than 2,000 folder records.')
            state['revision']=before['revision']+1
            token=uuid.uuid4().hex[:12]
            record={'before':before,'after':self._digest(state),'action':action,'at':time.time()}
            if self.operations.is_symlink():raise ValueError('Folder recovery cannot be a symbolic link.')
            _write_atomic(self.operations/(token+'.json'),json.dumps(record,ensure_ascii=False))
            _write_atomic(self.file,json.dumps(state,ensure_ascii=False))
            return {**self.public(state),'operation':token}

    @classmethod
    def _parent(cls,state,key,allow_root=True):
        if key is None and allow_root:return None
        if (not isinstance(key,str) or key not in state['nodes'] or state['nodes'][key].get('removed')
                or cls.trashed_ancestor(state,key) or state['nodes'][key].get('trash_root')):
            raise ValueError('Choose an active folder.')
        return key

    @classmethod
    def _unique(cls,state,parent,name,exclude=None):
        if any(key!=exclude and not node.get('removed') and not cls.trashed_ancestor(state,key) and node['parent']==parent and
               node['name'].casefold()==name.casefold() for key,node in state['nodes'].items()):
            raise ValueError('A folder with that name already exists at this destination.')

    def ensure_path(self,value):
        with self.drafts.lock:
            state=self.load();before=self._digest(state)
            ident=self._ensure_path(state,folder_parts(value))
            if self._digest(state)!=before or not self.file.exists():
                state['revision']+=1
                _write_atomic(self.file,json.dumps(state,ensure_ascii=False))
            return ident
