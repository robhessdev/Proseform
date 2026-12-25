"""Proseform: a minimal local writing app. Editor and Gemma writing tools on one page, autosaved to disk.

Runs only on this Mac (127.0.0.1). Start it with start-proseform.command or:
    python3 proseform_app.py --local-ai
"""
import argparse
import json
import re
import subprocess
from datetime import datetime
from itertools import count
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from proseform_backup import LibraryBackup
from proseform_history import History
from proseform_model import LOCAL_MODELS, LocalModel, LocalModelError
from proseform_manuscript import manuscript_docx
from proseform_import import import_document
from proseform_store import DraftConflict, Drafts, LibraryLock
from proseform_vision import VisionBoard
from proseform_tools import CustomTools
from proseform_policy import NetworkPolicy, NetworkRestricted
from writing_suggestions import new_direction, suggest, writing_tool

HERE = Path(__file__).resolve().parent
DEFAULT_DATA = HERE / "data"
PORT = 8769
DRAFT_PATH = re.compile(r"/api/drafts/([0-9a-f]{12})(/save|/versions|/restore|/trash|/preview|/folder)?")


def google_drive_folder():
    """The My Drive folder that Google Drive for desktop keeps on this Mac, if it is installed."""
    home = Path.home()
    for candidate in sorted((home / "Library" / "CloudStorage").glob("GoogleDrive-*/My Drive")) + \
            [home / "Google Drive" / "My Drive", home / "My Drive"]:
        if candidate.is_dir():
            return candidate
    return None


def safe_name(title):
    return re.sub(r'[\\/:*?"<>|]+', " ", title).strip() or "Untitled"


def write_export(folder, name, data):
    for index in count(1):
        suffix = f" ({index})" if index > 1 else ""
        path = folder / f"{name}{suffix}.docx"
        try:
            handle = path.open("xb")
        except FileExistsError:
            continue
        try:
            with handle:
                handle.write(data)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return path


def write_drive_copy(folder, name, text, manuscript):
    for index in count(1):
        suffix = f" ({index})" if index > 1 else ""
        copy = folder / f"{name}{suffix}"
        try:
            copy.mkdir()
        except FileExistsError:
            continue
        text_path = copy / "Draft.txt"
        word_path = copy / "Draft.docx"
        try:
            text_path.write_text(text, encoding="utf-8")
            word_path.write_bytes(manuscript)
        except OSError:
            text_path.unlink(missing_ok=True)
            word_path.unlink(missing_ok=True)
            copy.rmdir()
            raise
        return copy


def handler_for(drafts, model, *, schedule_backups=False, local_backup_folder=None, drive_mirror=None,
                fixed_drive_destination=False, personal_ai=False, isolated_root=None, mirror_allowance=None, projects=None, project_id=None, workspace_services=None,
                public_policy=None):
    # Only a personal build opts in. Public/default handlers never read a cloud key.
    public_workspace = public_policy is not None
    if public_workspace and (personal_ai or isolated_root is not None or workspace_services or drive_mirror or mirror_allowance or schedule_backups):
        raise ValueError("Public workspace cannot attach private/external services.")
    policy = public_policy if public_workspace else workspace_services.policy if workspace_services else NetworkPolicy(drafts.folder)
    gemini = workspace_services.gemini if workspace_services else None
    if personal_ai and not workspace_services:
        from proseform_gemini import GeminiModel
        gemini = GeminiModel()
        gemini.network_policy = policy
    custom_tools = CustomTools(drafts.folder)
    history = History(drafts.folder)
    vision = VisionBoard(drafts.folder)
    drive_folder=(lambda:None) if public_workspace or isolated_root is not None or workspace_services else google_drive_folder
    backup = LibraryBackup(drafts, history, vision, drive_folder, local_folder=local_backup_folder)
    mirror = None
    if drive_mirror:
        from proseform_drive import DriveMirror
        mirror = DriveMirror(drafts, drive_folder, drive_mirror,
                             fixed_destination=fixed_drive_destination,root_boundary=isolated_root,allowance=mirror_allowance)
    if workspace_services:
        mirror = workspace_services.mirrors.for_story(drafts,project_id)
    def suggestion_model(data):
        if isolated_root is not None:raise NetworkRestricted('External AI services are disabled in the fictional native test profile.')
        cloud_session = None
        if public_workspace:
            if data.get('provider') != 'local':
                raise NetworkRestricted('Select and connect Local AI explicitly. Cloud providers are unavailable.')
            if 'draft_id' in data:drafts.load(data['draft_id'])
            return model
        if workspace_services:
            if data.get('provider') not in ('local','gemini'):
                raise NetworkRestricted('Select an AI provider explicitly.')
            if data.get('provider') == 'gemini':
                if data.get('cloud_consent') is not True:
                    raise NetworkRestricted('Confirm sending this selected excerpt to Gemini first.')
                # Capture admission before draft IO so disconnect/reconnect while
                # resolving the document cannot reuse consent on a new session.
                cloud_session = gemini.session()
                drafts.load(data.get('draft_id'))
            elif 'draft_id' in data:
                # Legacy local API clients may omit the ID, but any provided
                # document must belong to the active, non-trashed story.
                drafts.load(data.get('draft_id'))
        if personal_ai and data.get("provider") == "gemini":
            policy.require_external()
            if not workspace_services:
                resume_gemini()
                cloud_session = gemini.session()
            return cloud_session  # Bind the entire request/retries to this connection epoch.
        if data.get("provider", "local") != "local":
            raise ValueError("Cloud AI is disabled in public V1. Choose optional Local AI.")
        return model

    def resume_gemini():
        with policy.external_operation():
            from proseform_native import remembered_key
            if gemini.key is None:
                key = remembered_key()
                if key:
                    gemini.connect(key, True)
            return gemini.key is not None

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def send(self, status, body, kind="application/json", headers=()):
            if kind == "application/json":
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", kind if kind.startswith("application/vnd") else kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; media-src blob:; "
                             "form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("Referrer-Policy", "same-origin" if public_workspace else "no-referrer")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def json_body(self, limit):
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= limit or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request.")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("Invalid request.")
            return body

        def log_message(self, format, *args):
            pass  # keep the Terminal window quiet; errors still reach the page

        def do_GET(self):
            self.route("GET")

        def do_POST(self):
            self.route("POST")

        def route(self, method):
            path = urlsplit(self.path).path
            # Only this Mac's own pages may use the app (blocks other websites from posting to it).
            if self.headers.get("Host") not in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"):
                return self.send(403, {"error": "Open Proseform at http://127.0.0.1:%d" % self.server.server_port})
            site = self.headers.get("Sec-Fetch-Site")
            origin = self.headers.get("Origin")
            expected_origin = "http://" + self.headers.get("Host", "")
            if origin is not None and origin != expected_origin:
                return self.send(403, {"error": "Requests must come from Proseform itself."})
            if (method == "POST" or path.startswith("/api/")) and site not in (None, "same-origin", "none"):
                return self.send(403, {"error": "Requests must come from Proseform itself."})
            if method == "POST" and self.headers.get_content_type() != "application/json":
                return self.send(415, {"error": "Use a Proseform JSON request."})
            try:
                if method == "GET" and path in ("/", "/proseform", "/write4d"):
                    html = (HERE / "proseform.html").read_bytes().replace(
                        b'/*proseform-personal-ai*/false', b'true' if personal_ai else b'false').replace(
                        b'/*proseform-isolated-test*/false',b'true' if isolated_root is not None else b'false').replace(
                        b'/*proseform-workspace-projects*/false', b'true' if projects else b'false').replace(
                        b'/*proseform-public-source*/false', b'true' if public_workspace else b'false')
                    if (isolated_root is not None or projects) and b'<!--astra-workspace-->' in html:
                        # Local, fixed sources only. Keep the existing inline-only CSP.
                        collection = (HERE / 'astra-collection.json').read_text(encoding='utf-8')
                        # This fixed, locally curated presentation catalog is separate
                        # from the earned-award ledger. Never inject it into a Daily build.
                        collection = json.dumps(json.loads(collection), ensure_ascii=True).replace('<', r'\u003c').encode()
                        html = html.replace(b'<!--astra-workspace-->',
                            b'<style>' + (HERE / 'astra.css').read_bytes() + b'</style>' +
                            b'<script>window.__ASTRA_COLLECTION__=' + collection + b';</script>' +
                            b'<script>' + (HERE / 'astra.js').read_bytes() + b'</script>')
                    if projects:
                        import base64
                        catalog = json.dumps(projects.catalog).replace('<', r'\u003c').encode()
                        html = html.replace(b'/*astra-catalog*/null', catalog, 1)
                        if not public_workspace:
                            html = html.replace(b'/*astra-icon*/""', b'"data:image/png;base64,' +
                                base64.b64encode((HERE/'preview-indigo.png' if (HERE/'preview-indigo.png').exists() else HERE/'desktop/icons/preview-indigo.png').read_bytes()) + b'"',1)
                    if public_workspace:
                        # Install before the editor's own story-routing fetch
                        # wrapper. The capability stays in this origin's tab
                        # session; never attach it to a foreign origin or redirect.
                        bridge=b"""<script>(()=>{const request=window.fetch.bind(window);window.fetch=(input,options={})=>{const destination=new URL(input instanceof Request?input.url:input,location.href);if(destination.origin!==location.origin)return Promise.reject(new Error('External requests are unavailable in this source edition.'));const cap=sessionStorage.getItem('proseform-public-session');if(!cap)return Promise.reject(new Error('This local session is closed. Reopen Proseform.'));const headers=new Headers(input instanceof Request?input.headers:undefined);new Headers(options.headers||{}).forEach((v,k)=>headers.set(k,v));headers.set('X-Proseform-Session',cap);return request(input,{...options,headers,redirect:'error'});};})();</script>"""
                        marker=b'<meta charset="utf-8">'
                        if marker not in html:raise ValueError('The public application document is incomplete.')
                        html=html.replace(marker,marker+bridge,1)
                    return self.send(200, html, "text/html")
                if public_workspace:
                    # Public runtime contains no provider credentials, cloud
                    # connection, synced-folder discovery or native generation.
                    if path in ('/api/gemini','/api/vision/generate','/api/backup','/api/backup-drive',
                                '/api/drive-copy','/api/export-drive','/api/finder','/api/trash/empty','/api/assign'):
                        raise NetworkRestricted('This feature is unavailable in the local-only source edition.')
                    if path=='/api/drive-mirror':
                        if method=='GET':return self.send(200,dict(enabled=False,available=False,
                            problem='Cloud mirroring is unavailable in the local-only source edition.'))
                        raise NetworkRestricted('Cloud mirroring is unavailable in the local-only source edition.')
                    if path=='/api/vision/image-providers':
                        return self.send(200,dict(apple=False,gemini=False,restricted=True))
                if projects:
                    if path == '/api/stories':
                        if method=='GET':
                            return self.send(200,dict(stories=projects.catalog,loose=projects.unassigned()))
                        return self.send(200,projects.create(self.json_body(4000).get('name')))
                    if path == '/api/assign' and method=='POST':
                        return self.send(200,projects.assign(project_id,self.json_body(4000).get('id')))
                    legacy_bulk = ('/api/backup','/api/backup-drive','/api/drive-copy','/api/export-drive','/api/trash/empty','/api/finder')
                    blocked_test = ('/api/drive-mirror','/api/library-backup','/api/gemini','/api/local-ai','/api/vision/generate','/api/writing','/api/writing/tool','/api/writing/direction')
                    if method=='POST' and (path in legacy_bulk or (not workspace_services and not public_workspace and path in blocked_test)):
                        raise NetworkRestricted('External services and bulk removal are disabled in Astra.')
                if method == "GET" and path == "/api/drafts":
                    with drafts.lock:
                        documents=drafts.list()
                        warnings=getattr(drafts.filing,'warnings',[])
                        return self.send(200, {"drafts":documents,"warnings":warnings})
                if method == 'GET' and path == '/api/network-policy':
                    return self.send(200,{**policy.status(),'isolated_test':isolated_root is not None})
                if method == 'POST' and path == '/api/network-policy':
                    body=self.json_body(1000)
                    locks=[lock for lock in (getattr(model,'inference',None),getattr(gemini,'inference',None)) if lock is not None]
                    return self.send(200,policy.set_enabled(body.get('enabled'),confirm_exit=body.get('confirm_exit'),inference_locks=locks))
                if method=='POST' and path=='/api/recovery-copy':
                    return self.send(200,drafts.recovery_copy(self.json_body(25_000_000)))
                if method == "POST" and path == "/api/drafts":
                    body = self.json_body(4_000)
                    location = {'folder_id': body['folder_id']} if 'folder_id' in body else {}
                    return self.send(200, drafts.create(body.get("title", "Untitled"), reference=body.get("reference", False), **location))
                if method == 'GET' and path == '/api/folders':
                    return self.send(200,drafts.filing.public())
                if method == 'POST' and path == '/api/folders':
                    request = self.json_body(8000)
                    if projects:
                        if request.get('id')==project_id and request.get('action')!='default':
                            raise ValueError('The story root must stay in place.')
                        if request.get('action') in ('move','create') and request.get('parent') is None:
                            request['parent']=project_id
                    result = drafts.filing.change(request)
                    if mirror: mirror.reconcile()
                    return self.send(200,result)
                if method == 'POST' and path == '/api/filing':
                    result = drafts.file_document(self.json_body(4000))
                    if mirror: mirror.enqueue(result['id'])
                    return self.send(200,result)
                if method == "POST" and path in ("/api/merge", "/api/merge/undo"):
                    body = self.json_body(4000)
                    result = drafts.undo_merge(body.get('token')) if path.endswith('/undo') else drafts.merge(body)
                    if mirror:
                        mirror.enqueue(result['id'])
                        if result.get('action') == 'trash': mirror.enqueue_trash(result['second'])
                        else: mirror.enqueue(result['second'])
                    return self.send(200, result)
                if method == "POST" and path == "/api/trash/empty":
                    if mirror:
                        mirror.flush()
                        if mirror.state['removed']: raise ValueError('Wait for pending Drive removals before emptying Trash.')
                    return self.send(200, drafts.empty_trash())
                if method == "POST" and path == "/api/discard-empty":
                    body = self.json_body(4000)
                    with drafts.lock:
                        doc = drafts._read(body.get('id'))
                        drafts._check_revision(doc, body.get('revision'))
                        if doc['title'] != 'Untitled' or doc['text'].strip(): raise ValueError('Only empty Untitled documents can be discarded.')
                        drafts._path(doc['id']).unlink()
                    return self.send(200, {'discarded': True})
                if method == "POST" and path == "/api/import/plan":
                    name = self.json_body(4000).get('name')
                    if not isinstance(name, str) or not name or len(name) > 1000:
                        raise ValueError('Choose a document filename.')
                    title = Path(name).stem[:200] or 'Imported document'
                    return self.send(200, {'title': drafts._title(title), 'candidates': drafts.import_candidates(title)})
                if method == "POST" and path == "/api/import":
                    body = self.json_body(14_000_000)
                    title, text = import_document(body.get("name", ""), body.get("data"))
                    location = {'folder_id': body['folder_id']} if 'folder_id' in body else {}
                    result = drafts.import_text(title, text, body.get('replace'), body.get('revision'), **location)
                    if mirror: mirror.enqueue(result['id'])
                    return self.send(200, result)
                match = DRAFT_PATH.fullmatch(path)
                if match and method == "GET" and not match.group(2):
                    return self.send(200, drafts.load(match.group(1)))
                if match and method == "GET" and match.group(2) == "/versions":
                    return self.send(200, {"versions": drafts.versions(match.group(1))})
                if match and method == "GET" and match.group(2) == "/preview":
                    name = parse_qs(urlsplit(self.path).query).get("version", [""])[0]
                    value = drafts.version_text(match.group(1), name)
                    return self.send(200, {**value, 'draft_id': match.group(1), 'version': name,
                                           'digest': drafts.version_digest(value)})
                if match and method == "POST" and match.group(2) == "/restore":
                    body = self.json_body(4_000)
                    digest = body.get('preview_digest')
                    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
                        raise ValueError('Load a version preview before restoring.')
                    result = drafts.restore(match.group(1), body.get("version"), body.get("revision"), digest)
                    if mirror: mirror.enqueue(match.group(1))
                    return self.send(200, result)
                if match and method == "POST" and match.group(2) == "/trash":
                    drafts.trash(match.group(1), self.json_body(4_000).get("revision"))
                    if mirror: mirror.enqueue_trash(match.group(1))
                    return self.send(200, {"trashed": True})
                if match and method == "POST" and match.group(2) == "/folder":
                    result = drafts.move_folder(match.group(1), self.json_body(4_000).get("folder", ""))
                    if mirror: mirror.enqueue(match.group(1))
                    return self.send(200, result)
                if match and method == "POST" and match.group(2) == "/save":
                    body = self.json_body(8_500_000)
                    result = drafts.save(match.group(1), body.get("title"), body.get("text"), body.get("revision"))
                    if mirror: mirror.enqueue(match.group(1))
                    return self.send(200, result)
                if method == "GET" and path == "/api/timeline":
                    return self.send(200, {**drafts.timeline(), **history.storyboard_dates()})
                if method == "POST" and path == "/api/timeline":
                    return self.send(200, {**drafts.change_timeline(self.json_body(8_500_000)),
                                           **history.storyboard_dates()})
                if method == "GET" and path == "/api/history":
                    return self.send(200, history.visible(history.load(), drafts.timeline()["cards"]))
                if method == "POST" and path == "/api/history":
                    return self.send(200, history.visible(history.change(self.json_body(8_500_000)), drafts.timeline()["cards"]))
                if method == "POST" and path == "/api/history/link":
                    body = self.json_body(4_000)
                    card = next((item for item in drafts.timeline()["cards"] if item["id"] == body.get("id")), None)
                    if card is None:
                        raise ValueError("That Storyboard note was not found.")
                    return self.send(200, history.link_card(card, body.get("year")))
                if method == "GET" and path == "/api/trash":
                    tree=drafts.filing.public()
                    return self.send(200, {"drafts": drafts.list_trash(),'folders':tree['trash_folders'],'revision':tree['revision']})
                if method == "POST" and path == "/api/trash/restore":
                    restored = drafts.restore_trash(self.json_body(4_000).get("id"))
                    if mirror: mirror.enqueue(restored["id"])
                    return self.send(200, restored)
                if method == "POST" and path == "/api/finder":
                    if isolated_root is not None:raise NetworkRestricted('External helpers are disabled in isolated native testing.')
                    folder = self.json_body(4_000).get("folder")
                    if folder not in {"drafts", "versions", "trash"}:
                        raise ValueError("Choose drafts, backups, or trash.")
                    target = (drafts.folder / folder).resolve()
                    target.mkdir(parents=True, exist_ok=True)
                    if subprocess.run(["/usr/bin/open", "-a", "Finder", str(target)], timeout=5).returncode:
                        raise ValueError("Finder could not open this folder.")
                    return self.send(200, {"opened": True, "path": str(target)})
                if method == "GET" and path == "/api/settings":
                    return self.send(200, drafts.settings())
                if method == "POST" and path == "/api/settings":
                    return self.send(200, drafts.save_settings(self.json_body(8_000)))
                if method == "POST" and path == "/api/export":
                    body = self.json_body(16_000)
                    draft = drafts.load(body.get("id"))
                    if projects or 'revision' in body:
                        if type(body.get('revision')) is not int or draft['revision'] != body['revision']:
                            raise DraftConflict('Export stopped. A newer version exists. Reopen the draft to review it.')
                    layout = body.get("layout", "document")
                    data = manuscript_docx(draft["title"], draft["text"], drafts.settings(), layout=layout, include_title=body.get("include_title", False))
                    name = safe_name(draft["title"])
                    suffix = " (manuscript)" if layout == "manuscript" else ""
                    exports = drafts.folder / "exports"
                    exports.mkdir(parents=True, exist_ok=True)
                    write_export(exports, f"{name}{suffix}", data)
                    return self.send(200, data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                     [("Content-Disposition", f"attachment; filename*=UTF-8''{quote(name + suffix)}.docx")])
                if method == "POST" and path == "/api/backup-drive":
                    draft = drafts.load(self.json_body(4_000).get("id"))
                    # Keep the legacy route's request-time lookup (including
                    # test mocks); isolated artifacts never discover real Drive.
                    drive = None if isolated_root is not None else google_drive_folder()
                    if drive is None:
                        raise ValueError("Google Drive for desktop isn't set up on this Mac, so there's no Drive folder to copy to.")
                    folder = drive / "Proseform Backups"
                    folder.mkdir(exist_ok=True)
                    name = f"{safe_name(draft['title'])} {datetime.now():%Y-%m-%d %H-%M-%S}"
                    text = draft["text"]
                    manuscript = manuscript_docx(draft["title"], draft["text"], drafts.settings(), layout="writing")
                    copy = write_drive_copy(folder, name, text, manuscript)
                    return self.send(200, {"message": f"Copied to Google Drive › My Drive › Proseform Backups › {copy.name}. Check Drive for upload status."})
                if method == "POST" and path == "/api/drive-mirror":
                    if mirror is None:
                        raise ValueError("Drive mirroring is unavailable in this session.")
                    body=self.json_body(8000)
                    create_root=body.get('create_root') is True
                    if body.get('action')=='preview':return self.send(200,mirror.preview(body.get('root'),create_root=create_root))
                    if body.get('action')=='configure':return self.send(200,mirror.configure(body.get('root'),body.get('token'),create_root=create_root))
                    if body.get('enabled') is True and not isinstance(body.get('token'),str):
                        raise DraftConflict('Preview the current mirror destination and scope before enabling it.')
                    return self.send(200, mirror.set_enabled(body.get("enabled"),body.get('token')))
                if method == "GET" and path == "/api/drive-mirror":
                    return self.send(200, mirror.status() if mirror else {"enabled": False})
                if method == "GET" and path == "/api/library-backup":
                    return self.send(200, backup.status())
                if method == "POST" and path == "/api/library-backup":
                    body = self.json_body(1000)
                    if "automatic" in body:
                        if public_workspace:raise NetworkRestricted('Cloud backup is unavailable in the local-only source edition.')
                        return self.send(200, backup.set_automatic(body["automatic"]))
                    destination = body.get("destination")
                    if public_workspace and destination!='mac':
                        raise NetworkRestricted('Only local recovery archives are available in the source edition.')
                    if workspace_services and destination != 'mac':
                        raise NetworkRestricted('Workspace backup is local only. Configure the separate one-way DOCX mirror for Drive.')
                    if destination not in ("mac", "drive"):
                        raise ValueError("Choose Mac or Google Drive.")
                    target = backup.create(destination)
                    return self.send(200, {"name":target.name,"warning":backup.problem})
                if method == "GET" and path == "/api/vision/image-providers":
                    if policy.enabled or isolated_root is not None:return self.send(200,{'apple':False,'gemini':False,'restricted':True})
                    with policy.external_operation():
                        from proseform_native import image_studio_available
                        return self.send(200, {"apple": image_studio_available(), "gemini": False})
                if method == "POST" and path == "/api/vision/generate":
                    if isolated_root is not None:raise NetworkRestricted('Image helpers are disabled in isolated native testing.')
                    body = self.json_body(18_000)
                    prompt, style = body.get("prompt"), body.get("style")
                    provider = body.get("provider", "apple")
                    if provider == "gemini":
                        return self.send(403, {"error": "Cloud image generation is disabled in public V1."})
                    if provider != "apple":
                        raise ValueError("Choose an available image generator.")
                    from proseform_native import STYLES, generate_image
                    if (not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 3200
                            or not isinstance(style, str) or style not in STYLES):
                        raise ValueError("Add a description under 3,200 characters and choose a style.")
                    with policy.external_operation():
                        image = generate_image(prompt, style)
                    return self.send(200, {"image": image})
                if method == "GET" and path == "/api/vision":
                    board = vision.load()
                    targets = {
                        "storyboard": [{"id": card["id"], "title": card["title"]}
                                       for card in drafts.timeline()["cards"]],
                        "timeline": [{"id": event["id"], "title": f'{event["year"]} · {event["title"]}'}
                                     for event in history.visible(history.load(), drafts.timeline()["cards"])["events"] if not event.get("trashed")],
                    }
                    return self.send(200, {**board, "targets": targets})
                if method == "POST" and path == "/api/vision":
                    body = self.json_body(54_000_000)
                    with drafts.lock, history.lock:
                        if projects and body.get('action') in ('add','edit'):
                            # Existing unavailable links must survive unrelated edits. Validate
                            # only changed nonempty targets, against active items in this story.
                            old = next((c for c in vision.load()['cards'] if c['id']==body.get('id')), {})
                            cards = drafts.timeline()['cards']
                            events = history.visible(history.load(), cards)['events']
                            if body.get('storyboard_id') and body['storyboard_id'] != old.get('storyboard_id') and not any(c['id']==body['storyboard_id'] for c in cards):
                                raise ValueError('Choose a card in this story.')
                            if body.get('timeline_id') and body['timeline_id'] != old.get('timeline_id') and not any(e['id']==body['timeline_id'] and not e.get('trashed') for e in events):
                                raise ValueError('Choose an active event in this story.')
                        return self.send(200, vision.edit(body))
                if method == "POST" and path == "/api/vision/reuse":
                    return self.send(200, vision.reuse(self.json_body(4000), drafts, history))
                if path == "/api/local-ai" and method == "GET":
                    if isolated_root is not None:return self.send(200,{'ready':False,'reason':'External model services are disabled in isolated native testing.'})
                    return self.send(200, model.status())
                if path == "/api/local-ai" and method == "POST":
                    if isolated_root is not None:raise NetworkRestricted('Model operations are disabled in isolated native testing.')
                    body = self.json_body(1000)
                    action = body.get('action')
                    if public_workspace:
                        if action=='start': return self.send(200,model.prepare())
                        if action=='stop': return self.send(200,model.unload())
                        raise ValueError('Connect or disconnect the existing local model. Load or switch models manually in LM Studio.')
                    if personal_ai:
                        if action == 'stop':
                            return self.send(200, model.unload(instance_id=body.get('instance_id')))
                        if action == 'switch' and body.get('instance_id') and body.get('model'):
                            return self.send(200, model.prepare(body['model'], replace=body['instance_id']))
                        if action == 'start':
                            return self.send(200, model.prepare(body.get('model')))
                        raise ValueError('Choose a model to start, switch or unload.')
                    if action not in ('start', 'stop'):
                        raise ValueError('Choose start or stop for Local AI.')
                    return self.send(200, model.prepare() if action == 'start' else model.unload())
                if path == "/api/gemini":
                    if isolated_root is not None:raise NetworkRestricted('Keychain and cloud services are disabled in isolated native testing.')
                    if not personal_ai:
                        return self.send(403, {"error": "Cloud AI is disabled in public V1."})
                    with policy.external_operation():
                        from proseform_native import forget_key, store_key, workspace_keychain
                        if method == "GET":
                            return self.send(200, {"connected": bool(gemini.key) if workspace_services else resume_gemini()})
                        body = self.json_body(1000)
                        if workspace_services and body.get("resume") is True:
                            if gemini.key is not None:
                                return self.send(200,{"connected":True,"keychain_status":"connected"})
                            result=workspace_keychain("get")
                            if result.status=="connected":
                                gemini.connect(result.key,True)
                            return self.send(200,{"connected":bool(gemini.key),"keychain_status":result.status})
                        if body.get("disconnect") is True:
                            gemini.disconnect()
                            if workspace_services:
                                result=workspace_keychain("forget")
                                return self.send(200,{"connected":False,"forget_failed":result.status!="forgotten","keychain_status":result.status})
                            return self.send(200, {"connected": False, "forget_failed": not forget_key()})
                        key = body.get("key")
                        gemini.connect(key, body.get("free_tier"))
                        remember = body.get("remember") is True
                        if workspace_services:
                            if not remember:return self.send(200,{"connected":True,"remember_failed":False})
                            result=workspace_keychain("save",key)
                            return self.send(200,{"connected":True,"remember_failed":result.status!="saved","keychain_status":result.status})
                        return self.send(200, {"connected": True, "remember_failed": remember and not store_key(key)})
                if method == "POST" and path == "/api/writing":
                    body = self.json_body(8_000)
                    return self.send(200, suggest(suggestion_model(body), body))
                if method == "POST" and path == "/api/writing/direction":
                    body = self.json_body(8_000)
                    return self.send(200, new_direction(suggestion_model(body), body))
                if method == "GET" and path == "/api/custom-tools":
                    return self.send(200, {"tools":custom_tools.list()})
                if method == "POST" and path == "/api/custom-tools":
                    return self.send(200, custom_tools.save(self.json_body(16000)))
                if method == "POST" and path == "/api/writing/tool":
                    body = self.json_body(100_000)
                    if str(body.get('kind','')).startswith('custom-'):
                        return self.send(200, custom_tools.run(suggestion_model(body),body))
                    return self.send(200, writing_tool(suggestion_model(body), body.get("kind"), body))
                return self.send(404, {"error": "Page not found."})
            except DraftConflict as error:
                return self.send(409, {"error": str(error), "conflict": True})
            except NetworkRestricted as error:
                return self.send(403, {'error':str(error)})
            except LocalModelError as error:
                return self.send(503, {"error": str(error)})
            except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as error:
                return self.send(400, {"error": str(error) or "Invalid request."})

    def close_services():
        if not workspace_services and isinstance(model, LocalModel) and model.started_here:
            try:
                model.unload(owned_only=True)
            except LocalModelError:
                pass  # The local library still needs its orderly shutdown.
        if mirror: mirror.close()
        backup.close()
        if not workspace_services and not public_workspace: policy.close()
    def start_services():
        if mirror: mirror.start()
        if schedule_backups: backup.start()
    Handler.start_services = staticmethod(start_services)
    Handler.close_backups = staticmethod(close_services)
    return Handler


def main():
    # This source distribution has one supported entry point. Do not expose
    # the old legacy source launcher with automatic synced-folder discovery.
    from proseform_public import main as public_main
    return public_main()


if __name__ == "__main__":
    raise SystemExit(main())
