"""Loopback-only connection and resource checks for Proseform's local models."""

import json
import re
import subprocess
import sys
from pathlib import Path
from threading import Lock
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from proseform_policy import validate_loopback_url

LM_STUDIO_URL = "http://127.0.0.1:1234"
OLLAMA_STATUS_URL = "http://127.0.0.1:11434/api/ps"
LOCAL_MODELS = {
    "e4b": ("Gemma 4 E4B", "gemma4-e4b"),
}
DAILY_MODELS = {**LOCAL_MODELS, "qwen": ("Qwen3.5 9B", "qwen3.5-9b-mlx")}


def _model_key(entry):
    """Only recognize installed, supported models, never arbitrary request IDs."""
    if entry.get("key") in {"gemma4-e4b", "gemma-4-e4b", "google/gemma-4-e4b"}:
        return "e4b"
    if (entry.get("key") == DAILY_MODELS["qwen"][1] and entry.get("format") == "mlx"
            and entry.get("publisher") == "lmstudio-community"
            and (entry.get("quantization") or {}).get("name") == "4bit"):
        return "qwen"
    return None


MAX_MODEL_CONTEXT = 8192
MAX_ANSWER_BYTES = 1_000_000
MIN_MEMORY_FREE_PERCENT = 25


class LocalModelError(RuntimeError):
    pass


class ProviderRequestError(LocalModelError):
    """A provider rejected or could not serve a request; never submit it again automatically."""

    provider_label = "Gemini"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise LocalModelError("The local AI endpoint unexpectedly redirected the request.")


def ollama_model_loaded():
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(validate_loopback_url(OLLAMA_STATUS_URL), timeout=0.5) as response:
            models = json.loads(response.read(64_000)).get("models")
        return isinstance(models, list) and bool(models)
    except (OSError, ValueError, AttributeError, LocalModelError):
        return False


def mac_memory_ok():
    if sys.platform != "darwin":
        return True
    try:
        value = subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            text=True, stderr=subprocess.DEVNULL, timeout=2,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        value = ""
    # Pause at warning as well as critical pressure on this 16 GB Mac.
    if value in {"1", "2", "4"}:
        return value == "1"

    # Some launch environments restrict the pressure-level sysctl. Require
    # extra headroom when the built-in query can report only a percentage.
    try:
        report = subprocess.check_output(
            ["/usr/bin/memory_pressure", "-Q"], text=True, stderr=subprocess.DEVNULL, timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"^System-wide memory free percentage: (\d{1,3})%$", report, re.MULTILINE)
    if not match:
        return None
    percentage = int(match[1])
    return percentage >= MIN_MEMORY_FREE_PERCENT if percentage <= 100 else None


class LocalModel:
    def __init__(self, model_key, *, daily=False):
        self.daily = daily
        self.models = DAILY_MODELS if daily else LOCAL_MODELS
        self.model_key = model_key
        self.selection = self.models[model_key] if model_key else None
        self.inference = Lock()
        self.started_here = False
        self.started_model_key = None

    def _forget_started(self):
        self.started_here = False
        self.started_model_key = None

    def _cleanup_started_locked(self):
        """Unload only an instance this object actually started, while holding inference."""
        identifier = self.started_here
        if not identifier:
            return True
        expected = self.started_model_key or {'proseform-gemma':'e4b','proseform-qwen':'qwen'}.get(identifier)
        catalog = self._request('/api/v1/models')['models']
        matches = [(_model_key(entry), item['id']) for entry in catalog
                   for item in entry['loaded_instances'] if item['id'] == identifier]
        if not matches:
            self._forget_started()
            return True
        if matches != [(expected, identifier)] or expected not in self.models:
            # The live identifier is no longer the one we know. Do not touch it.
            return False
        subprocess.run([str(Path.home()/'.lmstudio/bin/lms'), 'unload', identifier],
                       check=True, capture_output=True, timeout=30)
        # A successful CLI exit is not enough: confirm absence from the live catalog.
        remaining = self._request('/api/v1/models')['models']
        if any(item['id'] == identifier for entry in remaining for item in entry['loaded_instances']):
            return False
        self._forget_started()
        return True

    def _post_load_pause(self, reason):
        try:
            cleared = self._cleanup_started_locked()
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, LocalModelError):
            cleared = False
        suffix = (' The model I started was unloaded.' if cleared else
                  ' I could not verify that the newly loaded model was unloaded. Open LM Studio and unload it before retrying.')
        return {'ready': False, 'reason': reason + suffix}

    def prepare(self, target=None, *, replace=None):
        if self.selection is None:
            raise LocalModelError('Local AI is disabled in this edition.')
        if target is not None and (not isinstance(target, str) or target not in self.models):
            raise LocalModelError('Choose a supported local model.')
        if replace is not None and not (isinstance(replace, str) and replace and target in self.models):
            raise LocalModelError('Check the loaded model before switching.')
        name, default_key = self.models[target or self.model_key]
        if not self.inference.acquire(blocking=False):
            raise LocalModelError('A local model operation is already in progress.')
        try:
            if not mac_memory_ok() or ollama_model_loaded():
                raise LocalModelError('Close other model sessions and check memory pressure before starting Local AI.')
            # A compatible GUI-started server needs no CLI installation or reload.
            status = self.status()
            if status['ready'] and (target is None or target == status.get('local_key', self.model_key)):
                return status
            cli = Path.home() / '.lmstudio/bin/lms'
            if not cli.is_file():
                raise LocalModelError(f'Install LM Studio and its lms command, then download {name}.')
            if not status['ready']:
                subprocess.run([str(cli), 'server', 'start', '--port', '1234', '--bind', '127.0.0.1'],
                               check=True, capture_output=True, timeout=30)
                status = self.status()
                if status['ready'] and (target is None or target == status.get('local_key', self.model_key)):
                    return status
            catalog = self._request('/api/v1/models')['models']
            loaded = [(_model_key(entry), item['id']) for entry in catalog for item in entry['loaded_instances']]
            wanted = target or self.model_key
            key = next((entry['key'] for entry in catalog if _model_key(entry) == wanted), None)
            if loaded:
                # Only an explicit switch can replace the one reviewed, still-loaded instance.
                if (not replace or not status['ready'] or replace != status['instance_id']
                        or loaded != [(status.get('local_key'), replace)]):
                    raise LocalModelError('Unload other models in LM Studio before starting Proseform Local AI.')
                if not key:
                    raise LocalModelError(f'Download {name} in LM Studio before switching.')
                subprocess.run([str(cli), 'unload', replace], check=True, capture_output=True, timeout=30)
                self._forget_started()
                if any(entry['loaded_instances'] for entry in self._request('/api/v1/models')['models']):
                    raise LocalModelError('Another model is loaded. Check LM Studio before switching.')
            if self.daily and not key:
                raise LocalModelError(f'Download {name} in LM Studio first.')
            if self.daily and self._request('/v1/models')['data']:
                raise LocalModelError('Check that no models are loaded and Just-in-Time loading is off in LM Studio.')
            if not mac_memory_ok() or ollama_model_loaded():
                raise LocalModelError('Memory pressure or another model changed before loading. Local AI was not started.')
            identifier = 'proseform-qwen' if wanted == 'qwen' else 'proseform-gemma'
            tuning = [] if wanted == 'qwen' else ['--parallel', '1', '--ttl', '600']
            subprocess.run([str(cli), 'load', key or default_key, '--context-length', '4096',
                            *tuning, '--identifier', identifier, '-y'],
                           check=True, capture_output=True, timeout=60)
            self.started_here = identifier
            self.started_model_key = wanted
            # Loading weights can itself put a small Mac into warning pressure.
            # Check *after* loading, before declaring readiness or issuing inference.
            if mac_memory_ok() is not True or ollama_model_loaded():
                return self._post_load_pause('Local AI paused because memory pressure or another model became active during loading.')
            status = self.status()
            if not status.get('ready') or status.get('instance_id') != identifier:
                return self._post_load_pause('Local AI could not verify the newly loaded model. ' +
                                             status.get('reason', 'Check LM Studio server settings.'))
            if mac_memory_ok() is not True or ollama_model_loaded():
                return self._post_load_pause('Local AI paused because memory pressure or another model became active during loading.')
            return status
        except (OSError, subprocess.SubprocessError) as error:
            raise LocalModelError(f'Could not start Local AI. Open LM Studio and check that {name} is downloaded.') from error
        finally:
            self.inference.release()

    def unload(self, *, instance_id=None, owned_only=False):
        if self.selection is None:
            return {'ready':False, 'reason':'Local AI is disabled in this edition.'}
        if not self.inference.acquire(blocking=False):
            raise LocalModelError('Wait for the local suggestion to finish before unloading.')
        try:
            if owned_only:
                if not self._cleanup_started_locked():
                    return {'ready': False, 'reason': 'Could not verify the owned local model was unloaded. Check LM Studio.'}
                return {'ready':False, 'reason':'Local model unloaded. Start it when you need offline suggestions.'}
            catalog = self._request('/api/v1/models')['models']
            loaded = [(_model_key(entry), item['id']) for entry in catalog for item in entry['loaded_instances']]
            if self.daily:
                if not instance_id or len(loaded) != 1 or loaded[0][1] != instance_id or loaded[0][0] not in self.models:
                    raise LocalModelError('The loaded model changed. Check LM Studio before unloading.')
            for key, identifier in loaded:
                if key in self.models:
                    subprocess.run([str(Path.home()/'.lmstudio/bin/lms'), 'unload', identifier],
                                   check=True, capture_output=True, timeout=30)
            self._forget_started()
            return {'ready':False, 'reason':'Local model unloaded. Start it when you need offline suggestions.'}
        except (OSError, subprocess.SubprocessError) as error:
            raise LocalModelError('Could not unload the model. Use LM Studio to unload it.') from error
        finally:
            self.inference.release()

    def _request(self, path, payload=None, timeout=3):
        data = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
        opener = build_opener(ProxyHandler({}), NoRedirect())
        request = Request(validate_loopback_url(LM_STUDIO_URL + path), data=data, headers={"Content-Type": "application/json"})
        with opener.open(request, timeout=timeout) as response:
            data = response.read(MAX_ANSWER_BYTES + 1)
        if len(data) > MAX_ANSWER_BYTES:
            raise LocalModelError("The local AI response was too large.")
        return json.loads(data)

    def status(self):
        if self.selection is None:
            return {"ready": False, "reason": "Local AI is off. Start Proseform with --local-ai."}
        name = 'Qwen3.5 9B or Gemma 4 E4B' if self.daily else self.selection[0]
        try:
            catalog = self._request("/api/v1/models")["models"]
            loaded = [(_model_key(entry), instance) for entry in catalog
                      for instance in entry["loaded_instances"]]
            visible = {entry["id"] for entry in self._request("/v1/models")["data"]}
        except (OSError, URLError, ValueError, KeyError, TypeError, LocalModelError):
            return {"ready": False, "reason": "Start LM Studio’s local server at 127.0.0.1:1234."}
        # With JIT disabled the compatible API lists only live instance IDs; with JIT on it
        # also lists downloaded models that are not loaded. Any extra ID means JIT is on.
        # When every downloaded model is loaded the two modes look alike, but then JIT has
        # nothing left to load, so this is still safe.
        if visible != {instance["id"] for _, instance in loaded}:
            return {"ready": False, "reason": "Turn off Just-in-Time Model Loading in LM Studio’s Server Settings."}
        if not loaded:
            return {"ready": False, "reason": f"Click Start local model, or load {name} in LM Studio."}
        if len(loaded) != 1 or loaded[0][0] not in self.models:
            return {"ready": False, "reason": f"Keep only {name} loaded in LM Studio to use writing suggestions."}
        local_key, instance = loaded[0]
        name = self.models[local_key][0]
        context_length = instance.get("config", {}).get("context_length")
        if type(context_length) is not int or not 0 < context_length <= MAX_MODEL_CONTEXT:
            return {"ready": False, "reason": f"Reload {name} in LM Studio with a context length of {MAX_MODEL_CONTEXT:,} tokens or less."}
        status = {"ready": True, "model": name, "instance_id": instance["id"], "context_length": context_length}
        if self.daily:
            status["local_key"] = local_key
        return status
