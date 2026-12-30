import base64
import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit


def chat_endpoint(address):
    address = address.strip().rstrip('/')
    if not address:
        return ''
    try:
        parts = urlsplit(address)
        valid = (parts.scheme == 'https' and parts.hostname and parts.port != 0 and
                 address.isascii() and not any(char in address for char in '@?#\\') and
                 all(char.isprintable() and not char.isspace() for char in address))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError('请填写 HTTPS 接口地址，不含账号、密钥、参数或空格。')
    return address if address.endswith('/chat/completions') else address + '/chat/completions'


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def windows_crypto():
    import pywintypes
    import win32crypt
    return win32crypt


def protect(key):
    try:
        protected = windows_crypto().CryptProtectData(key.encode('utf-8'), '拾周', None, None, None, 1)
        return base64.b64encode(protected).decode('ascii')
    except Exception as error:
        raise ValueError('Windows 加密服务不可用，密钥未保存。') from error


class Preferences:
    def __init__(self, directory):
        self.path = directory / 'settings.json' if directory else None
        self.notes = self.journals = self.encrypted_key = ''
        self.endpoint = self.model = ''
        self.warning = ''
        if self.path and self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding='utf-8'))
                if not isinstance(data, dict) or not all(isinstance(item, str) for item in data.values()):
                    raise ValueError()
                self.notes = data.get('notes', '')
                self.journals = data.get('journals', '')
                self.encrypted_key = data.get('encrypted_key', '')
                self.endpoint = chat_endpoint(data.get('endpoint', ''))
                self.model = data.get('model', '')
            except (OSError, ValueError):
                self.warning = '设置文件无法读取。已暂停导出，重新保存会替换原设置。'

    @property
    def ai_ready(self):
        return bool(self.endpoint and self.model and self.encrypted_key)

    def api_key(self):
        try:
            raw = base64.b64decode(self.encrypted_key, validate=True)
            return windows_crypto().CryptUnprotectData(raw, None, None, None, 1)[1].decode('utf-8')
        except Exception as error:
            raise ValueError('无法读取本机密钥，请在设置里重新填写。') from error

    def save(self, notes, journals, key='', clear=False, endpoint=None, model=None):
        if not self.path:
            raise ValueError('临时会话无法保存设置。')
        endpoint = self.endpoint if endpoint is None else chat_endpoint(endpoint)
        model = self.model if model is None else model.strip()
        if self.encrypted_key and self.endpoint and endpoint != self.endpoint and not (key.strip() or clear):
            raise ValueError('更换接口时，请重新填写对应的 API Key 或先移除旧密钥。')
        encrypted = '' if clear else protect(key.strip()) if key.strip() else self.encrypted_key
        for folder in (notes, journals):
            if folder:
                if not Path(folder).is_absolute():
                    raise ValueError('请选择完整的文件夹路径。')
                Path(folder).mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=folder):
                    pass
        data = dict(notes=notes, journals=journals, encrypted_key=encrypted, endpoint=endpoint, model=model)
        atomic_write(self.path, json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8'))
        self.notes, self.journals, self.encrypted_key = notes, journals, encrypted
        self.endpoint, self.model = endpoint, model
        self.warning = ''

    def export(self, period, stamp, text):
        folder = self.notes if period == '随手记' else self.journals
        if not folder:
            return
        path = Path(folder) / ('拾周-' + period) / (stamp + '.md')
        content = ('# {} · {}\n\n{}\n'.format(stamp, period, text)).encode('utf-8')
        def marker(body):
            return b'<!-- Shizhou ' + hashlib.sha256(body).hexdigest().encode('ascii') + b' -->'
        if path.exists():
            heading, _, original = path.read_bytes().partition(b'\n')
            if heading != marker(original):
                raise OSError('文件已有其他编辑，未覆盖：' + str(path))
            if original == content:
                return
        atomic_write(path, marker(content) + b'\n' + content)
