"""Optional, bounded app network restriction; never a device-wide firewall.

Audit hooks guard Python requests at DNS/connect time as a backstop to explicit
provider/helper gates. External model runtimes, sync clients and OS services
need their own controls. No writing or addresses are logged by this module.
"""
from contextlib import contextmanager
import ipaddress
import json
from pathlib import Path
from threading import RLock
import sys
from urllib.parse import urlsplit
import weakref

from proseform_store import _write_atomic


class NetworkRestricted(PermissionError):
    pass


def loopback_host(host):
    if not isinstance(host,str) or '%' in host:return False
    try:return ipaddress.ip_address(host).is_loopback
    except ValueError:return False


def validate_loopback_url(url):
    try:
        parsed=urlsplit(url)
        if (parsed.scheme not in {'http','https'} or not loopback_host(parsed.hostname)
                or parsed.username is not None or parsed.password is not None or parsed.fragment
                or (parsed.port is not None and not 1<=parsed.port<=65535)):
            raise ValueError
    except (ValueError,TypeError,AttributeError):
        raise NetworkRestricted('Local AI requires an explicit loopback IP endpoint without credentials or redirects.') from None
    return url


_policies=weakref.WeakSet()
_registry_lock=RLock()


def _audit_network(event,args):
    if event not in {'socket.connect','socket.sendto','socket.sendmsg','socket.getaddrinfo','socket.gethostbyname','socket.gethostbyaddr'}:return
    with _registry_lock:restricted=any(policy.enabled for policy in tuple(_policies))
    if not restricted:return
    address=args[0] if event.startswith('socket.get') else args[-1]
    # UNIX-domain sockets are local IPC, outside the IP restriction.
    if not event.startswith('socket.get') and isinstance(address,(str,bytes)):return
    host=address[0] if isinstance(address,tuple) else address
    if not loopback_host(host):
        raise NetworkRestricted('Secure Local blocks external and LAN network requests. Exit it deliberately to use cloud features.')


sys.addaudithook(_audit_network)


class NetworkPolicy:
    def __init__(self,folder):
        self.file=Path(folder)/'network-policy.json'
        self.lock=RLock()
        self._last_enabled=False
        with _registry_lock:_policies.add(self)

    @property
    def enabled(self):
        try:
            if self.file.is_symlink():self._last_enabled=True;return True
            state=json.loads(self.file.read_text())
            if state.get('format')!=1 or type(state.get('enabled')) is not bool:
                self._last_enabled=True;return True
            self._last_enabled=state['enabled']
            return self._last_enabled
        except FileNotFoundError:return self._last_enabled
        except (OSError,ValueError,TypeError,AttributeError):
            self._last_enabled=True;return True

    def status(self):
        return {'enabled':self.enabled,'scope':'Proseform app requests; external runtimes, sync clients and OS services are separate.',
                'endpoint':'http://127.0.0.1:1234',
                'native_note':'Changing native OS Writing Tools restrictions requires a normal Daily restart.'}

    def set_enabled(self,enabled,*,confirm_exit=False,inference_locks=()):
        if type(enabled) is not bool:raise ValueError('Choose whether to restrict app networking.')
        if not self.lock.acquire(blocking=False):raise ValueError('Finish the active helper operation before changing Secure Local.')
        acquired=[]
        try:
            for lock in inference_locks:
                if not lock.acquire(blocking=False):raise ValueError('Wait for the active AI operation before changing Secure Local.')
                acquired.append(lock)
            if self.enabled and not enabled and confirm_exit is not True:
                raise ValueError('Confirm leaving Secure Local before enabling external app features.')
            if self.file.is_symlink():raise ValueError('Network preferences cannot be a symbolic link.')
            _write_atomic(self.file,json.dumps({'format':1,'enabled':enabled}))
            return self.status()
        finally:
            for lock in reversed(acquired):lock.release()
            self.lock.release()

    @contextmanager
    def external_operation(self):
        if not self.lock.acquire(blocking=False):raise ValueError('Another external helper operation is active.')
        try:
            self.require_external()
            yield
        finally:self.lock.release()

    def require_external(self):
        if self.enabled:raise NetworkRestricted('Secure Local blocks this cloud or external helper feature. Exit it deliberately first.')

    def close(self):
        with _registry_lock:_policies.discard(self)
