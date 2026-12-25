"""Fictional Astra workspaces. One store, lock domain and request handler per book."""
import json
import re
import shutil
from threading import RLock
from uuid import uuid4

from proseform_store import Drafts, _write_atomic
from proseform_folders import folder_name

ID = re.compile('[0-9a-f]{12}')


def write(path, value):
    _write_atomic(path, json.dumps(value, ensure_ascii=False))


def split_fixture(source, target, roots, assignments, *, references=()):
    """Publish only a complete copy. Keep the source and its operation history untouched.

    Only the explicitly reviewed root and record IDs confer ownership. Never
    guess from a label, adjacent card, year, or last open draft.
    """
    if target.exists() or not roots or len(set(roots)) != len(roots):
        raise ValueError('Choose a fresh destination and distinct stories.')
    stage = target.with_name('preparing-' + uuid4().hex)
    stage.mkdir(mode=0o700, parents=True)
    read = lambda file: json.loads((source / file).read_text())
    nodes = read('folders.json')['nodes']
    owners, inventory, catalog = {}, [], []
    for key in roots:
        if not ID.fullmatch(key) or nodes[key]['parent'] is not None:
            raise ValueError('Expected a verified root.')
        catalog.append(dict(id=key, name=nodes[key]['name']))
    for key in nodes:
        top = key
        for _ in range(len(nodes)):
            if not nodes[top]['parent']:
                break
            top = nodes[top]['parent']
        if top in roots:
            owners[key] = top
        else:
            inventory.append(['folder', key, nodes[key]['name']])
    for project in catalog:
        key = project['id']
        write(stage/key/'folders.json', dict(format=1, revision=0, aliases={}, legacy={},
              nodes={k:n for k,n in nodes.items() if owners.get(k)==key}, default_id=key))
    documents = {}
    for area in ['drafts','trash']:
        for file in (source/area).glob('*.json'):
            doc = json.loads(file.read_text())
            ident = doc['id']
            if not ID.fullmatch(ident) or file.stem != ident:
                raise ValueError('Unrecognized document identity.')
            key = owners.get(doc.get('folder_id'))
            if not key:
                inventory.append([area, ident, doc['title']])
                if area=="drafts" and not doc.get("folder"):
                    write(stage/"Loose"/area/file.name, doc)
                    if (source/"versions"/ident).exists():
                        shutil.copytree(source/"versions"/ident,stage/"Loose"/"versions"/ident)
                continue
            if ident in references:
                doc["reference"]=True
            documents[ident] = key
            write(stage/key/area/file.name, doc)
            versions = source/'versions'/ident
            if versions.exists():
                shutil.copytree(versions,stage/key/'versions'/ident)
    for file,field in [('timeline.json','cards'),('history.json','events'),('vision-board.json','cards')]:
        original = read(file)
        groups = {key:[] for key in roots}
        for item in original[field]:
            key = (documents.get(item['draft_id']) if item.get('draft_id')
                   else assignments.get(item['id']))
            if not key:
                inventory.append([file,item['id'],item['title']])
            else:
                groups[key].append(item)
        for key,items in groups.items():
            if items:
                write(stage/key/file, {**original,field:items})
    for key in roots:
        store = Drafts(stage/key)
        if not store.list():
            store.create()
    write(stage/'inventory.json',inventory)
    write(stage/'catalog.json',catalog)
    stage.rename(target)


class Projects:
    def __init__(self, path, *, allow_empty=False, strict=False):
        self.path = path
        self.lock = RLock()
        self.catalog = json.loads((path/'catalog.json').read_text())
        if strict and (not isinstance(self.catalog,list) or (not self.catalog and not allow_empty)
                       or len({x.get('id') for x in self.catalog if isinstance(x,dict)}) != len(self.catalog)
                       or len({str(x.get('name')).casefold() for x in self.catalog if isinstance(x,dict)}) != len(self.catalog)):
            raise ValueError('The story catalog is invalid; preserve it and review.')
        self.stores = {}
        self.strict = strict
        for item in self.catalog:
            key = item['id']
            if not isinstance(key,str) or not ID.fullmatch(key) or (path/key).is_symlink():
                raise ValueError('Unsafe story folder.')
            if strict and (not (path/key).is_dir() or not (path/key/'folders.json').is_file()):
                raise ValueError('The story folder is incomplete; no data was initialized.')
            book = Drafts(path/key,story_root_id=key)
            if book.filing.load()['nodes'][key]['name'] != item['name']:
                raise ValueError('Check the story catalog before opening.')
            self.stores[key] = book

    def create(self, name, *, demo=False):
        name = folder_name(name)
        with self.lock:
            if any(p['name'].casefold()==name.casefold() for p in self.catalog):
                raise ValueError('Choose a distinct story name.')
            key = uuid4().hex[:12]
            folder = self.path/key
            folder.mkdir(mode=0o700)
            write(folder/'folders.json',dict(format=1,revision=0,aliases={},legacy={},default_id=key,
                  nodes={key:dict(id=key,name=name,parent=None)}))
            store = Drafts(folder,story_root_id=key)
            first = store.create()
            project = dict(id=key,name=name,first=first['id'])
            if demo: project['demo'] = True
            write(self.path/'catalog.json',self.catalog+[project])
            self.stores[key] = store
            self.catalog.append(project)
            return project

    def assign(self, key, ident):
        # Claim a loose fictional draft by moving its intact JSON into this
        # project's store. Copy version history before publication. The frozen
        # source remains available for rollback.
        with self.lock:
            pending = self.unassigned()
            if not any(item[1]==ident for item in pending):
                raise ValueError('This item is no longer available.')
            store = self.stores[key]
            source = self.path/'Loose'
            with store.lock:
                target = store._path(ident)
                record = source/'drafts'/target.name
                versions = source/'versions'/ident
                if target.exists():
                    raise ValueError('This document is already filed.')
                if versions.exists():
                    shutil.copytree(versions,store.folder/'versions'/ident,dirs_exist_ok=True)
                target.parent.mkdir(exist_ok=True)
                record.rename(target)
                return store.load(ident)

    def unassigned(self):
        entries = json.loads((self.path/'inventory.json').read_text())
        return [e for e in entries if e[0]=='drafts' and ID.fullmatch(e[1])
                and (self.path/'Loose'/'drafts'/(e[1]+'.json')).is_file()]


def project_handler(path, model, root, *, workspace=False, services=None, public_policy=None):
    from proseform_app import handler_for
    public_workspace=public_policy is not None
    if public_workspace and (workspace or services is not None):
        raise ValueError('The public workspace cannot attach private production services.')
    books = Projects(path,strict=workspace or public_workspace)
    if workspace or public_workspace:
        for store in books.stores.values():
            outcomes=store.recover_pending_merges()
            if 'review_required' in outcomes:
                import sys
                print("A pending merge needs manual review; original copies retained.",file=sys.stderr)
    handlers = {}
    started = False
    if workspace and services is None:
        from proseform_workspace_services import WorkspaceServices
        services = WorkspaceServices(path.parent,model)
    if not workspace and services is not None:
        raise ValueError("Production services cannot be attached to fictional Preview.")

    def get(key):
        with books.lock:
            if key not in handlers:
                handlers[key] = handler_for(books.stores[key],model,isolated_root=None if workspace or public_workspace else root,
                    local_backup_folder=root/'Backups'/key, personal_ai=not public_workspace,
                    projects=books, project_id=key, workspace_services=services, public_policy=public_policy)
                if workspace and started: handlers[key].start_services()
            return handlers[key]

    initial = get(books.catalog[0]['id'])
    if workspace:
        # Prepare queues for all stories; actual workers start only after
        # the native server successfully binds its dedicated port.
        for key in books.stores: get(key)

    class Router(initial):
        def route(self, method):
            from urllib.parse import urlsplit
            url = urlsplit(self.path).path
            key = self.headers.get('X-Astra-Story')
            if url in ('/','/proseform','/write4d') and method=='GET':
                return initial.route(self,method)
            if key not in books.stores:
                return self.send(403,dict(error='Open a story first.'))
            return get(key).route(self,method)

        @staticmethod
        def start_services():
            nonlocal started
            with books.lock:
                if workspace and not started:
                    started=True
                    for handler in handlers.values():handler.start_services()

        @staticmethod
        def archive_projects():
            from proseform_backup import LibraryBackup
            from proseform_history import History
            from proseform_vision import VisionBoard
            # Keep the native shutdown snapshot, without combining books.
            failed=0
            with books.lock: snapshot=list(books.stores.items())
            for ident, store in snapshot:
                try:
                    LibraryBackup(store,History(store.folder),VisionBoard(store.folder),
                                  lambda: None,local_folder=root/'Backups'/ident).create('mac')
                except Exception:
                    # A damaged/unavailable story must not prevent unrelated
                    # stories from receiving their shutdown archives. No draft
                    # titles, texts, external paths or error payloads in logs.
                    failed+=1
            if failed:raise RuntimeError(f'{failed} of {len(snapshot)} story shutdown archives failed; all were attempted. Saved drafts remain in the library.')

        @staticmethod
        def close_backups():
            failed=0
            with books.lock: snapshot=list(handlers.values())
            for handler in snapshot:
                try:handler.close_backups()
                except Exception:failed+=1
            if services is not None:
                try:services.close()
                except Exception:failed+=1
            if failed:raise RuntimeError(f'{failed} workspace shutdown service(s) reported failure; all were attempted.')
    return Router
