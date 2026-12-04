"""定義 worker 版本包 manifest、內容雜湊與相容性檢查。

manifest 是版本包的契約，與傳輸方式分開：目前由 SSH 推送使用，之後若要讓
worker 向中央服務拉取，仍沿用同一個 release_id、archive 雜湊與協定欄位。
"""
from datetime import datetime, timezone
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from jsonschema import ValidationError

from contract_validation import validator_for

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / 'schemas' / 'release-manifest.schema.json'
SCHEMA_VERSION = 1
MIN_BOOTSTRAP = 1
MIN_DASHBOARD = 1
SIGNATURE_ALGORITHM = 'ed25519'
RELEASE_ID = re.compile(r'^[0-9a-f]{12}-[0-9a-f]{12}$')
COMMIT = re.compile(r'^[0-9a-f]{40}$')
DIGEST = re.compile(r'^[0-9a-f]{64}$')


def source_digest(root, files):
    """計算打包內容的穩定 SHA-256；檔案路徑與內容都納入。

    Args:
        root: repo 根目錄，用於轉成相對路徑。
        files: 要納入的檔案路徑清單。

    Returns:
        小寫十六進位 SHA-256。"""
    root = Path(root)
    digest = hashlib.sha256()
    ordered = sorted((Path(path) for path in files),
                     key=lambda path: path.relative_to(root).as_posix())
    for path in ordered:
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode('utf-8') + b'\0')
        digest.update(path.read_bytes() + b'\0')
    return digest.hexdigest()


def make_release_id(commit, digest):
    """由 commit 與內容雜湊產生不可變的 release_id。

    Args:
        commit: 完整 40 字元 git commit。
        digest: source_digest 的結果。

    Returns:
        ``<commit前12碼>-<內容前12碼>``。

    Raises:
        ValueError: commit 或 digest 格式不符。"""
    commit = (commit or '').lower()
    digest = (digest or '').lower()
    if not COMMIT.fullmatch(commit):
        raise ValueError('commit 必須是 40 字元十六進位')
    if not DIGEST.fullmatch(digest):
        raise ValueError('content digest 必須是 64 字元十六進位')
    return f'{commit[:12]}-{digest[:12]}'


def canonical_payload(manifest):
    """回傳簽章用的 canonical JSON；排除 signature 欄位並固定排序。"""
    unsigned = dict(manifest)
    unsigned.pop('signature', None)
    return json.dumps(unsigned, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8')


def _openssl(arguments, *, check=True):
    """執行 OpenSSL；找不到程式或失敗時轉成可讀的 ValueError。"""
    executable = shutil.which('openssl')
    if not executable:
        raise ValueError('找不到 openssl；簽章與驗證需要 OpenSSL')
    result = subprocess.run([executable, *arguments], capture_output=True, text=True)
    if check and result.returncode:
        detail = (result.stderr or result.stdout or '').strip()
        raise ValueError(f'openssl 失敗：{detail or result.returncode}')
    return result


def generate_keypair(private_key, public_key):
    """產生 Ed25519 簽章金鑰；私鑰限制為目前使用者可讀。"""
    private_key = Path(private_key)
    public_key = Path(public_key)
    private_key.parent.mkdir(parents=True, exist_ok=True)
    public_key.parent.mkdir(parents=True, exist_ok=True)
    _openssl(['genpkey', '-algorithm', 'ed25519', '-out', str(private_key)])
    _openssl(['pkey', '-in', str(private_key), '-pubout', '-out', str(public_key)])
    try:
        private_key.chmod(0o600)
    except OSError:
        pass
    return public_key


def sign_manifest(manifest, private_key, *, key_id):
    """以 Ed25519 私鑰簽 canonical manifest，並寫回 signature 欄位。"""
    private_key = Path(private_key)
    if not key_id:
        raise ValueError('簽章需要 key_id')
    if not private_key.is_file():
        raise OSError(f'找不到簽章私鑰：{private_key}')
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        payload = directory / 'manifest.payload'
        signature = directory / 'manifest.signature'
        payload.write_bytes(canonical_payload(manifest))
        _openssl(['pkeyutl', '-sign', '-inkey', str(private_key), '-rawin',
                  '-in', str(payload), '-out', str(signature)])
        value = base64.b64encode(signature.read_bytes()).decode('ascii')
    manifest['signature'] = {'algorithm': SIGNATURE_ALGORITHM,
                             'key_id': key_id, 'value': value}
    return manifest


def verify_manifest(manifest, public_key):
    """以固定的 Ed25519 公鑰驗證 manifest；失敗時拋出 ValueError。"""
    signature = manifest.get('signature')
    if not isinstance(signature, dict) or signature.get('algorithm') != SIGNATURE_ALGORITHM:
        raise ValueError('manifest 缺少 Ed25519 簽章')
    try:
        raw = base64.b64decode(str(signature.get('value') or ''), validate=True)
    except Exception as error:
        raise ValueError('manifest 簽章不是有效 base64') from error
    if len(raw) != 64:
        raise ValueError('manifest 簽章長度不符 Ed25519')
    public_key = Path(public_key)
    if not public_key.is_file():
        raise OSError(f'找不到簽章公鑰：{public_key}')
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        payload = directory / 'manifest.payload'
        signature_path = directory / 'manifest.signature'
        payload.write_bytes(canonical_payload(manifest))
        signature_path.write_bytes(raw)
        result = _openssl(['pkeyutl', '-verify', '-pubin', '-inkey', str(public_key),
                           '-rawin', '-in', str(payload), '-sigfile', str(signature_path)],
                          check=False)
        if result.returncode:
            detail = (result.stderr or result.stdout or '').strip()
            raise ValueError(f'manifest 簽章驗證失敗：{detail or result.returncode}')
    return manifest


def _stamp(value):
    """把 datetime 或字串轉成 manifest 使用的 ISO 8601 字串。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _archive_info(archive):
    """計算壓縮檔的 SHA-256 與大小。"""
    archive = Path(archive)
    digest = hashlib.sha256()
    with archive.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return {'name': archive.name, 'sha256': digest.hexdigest(),
            'size': archive.stat().st_size}


def build_manifest(release_id, version, digest, archive, *, channel='stable',
                   created_at=None, expires_at=None, signature=None,
                   min_bootstrap=MIN_BOOTSTRAP, min_dashboard=MIN_DASHBOARD,
                   notes=None):
    """組合 release manifest；呼叫端應再以 validate_manifest 檢查。

    Args:
        release_id: make_release_id 的結果。
        version: 已寫入 version.json 的版本資訊。
        digest: 打包內容的 SHA-256。
        archive: 壓縮檔路徑。
        channel: 發佈通道，目前為 stable。
        created_at: 建立時間；預設現在。
        expires_at: 選填的失效時間。
        signature: 保留欄位；目前為 None。
        min_bootstrap: 可安裝此版本的最低 bootstrap 版本。
        min_dashboard: 管理此版本的最低 dashboard 協定。
        notes: 選填說明。

    Returns:
        manifest 字典。

    Raises:
        ValueError: version 的識別與傳入值不一致。"""
    if version.get('release_id') != release_id or version.get('content_sha256') != digest:
        raise ValueError('version 與 manifest 的 release 識別不一致')
    manifest = {
        'manifest_schema_version': SCHEMA_VERSION,
        'release_id': release_id,
        'channel': channel,
        'created_at': _stamp(created_at) or _stamp(datetime.now(timezone.utc)),
        'archive': _archive_info(archive),
        'worker': {
            'commit': version.get('commit'),
            'dirty': version.get('dirty'),
            'built_at': version.get('built_at'),
            'source': version.get('source'),
            'release_id': release_id,
            'content_sha256': digest,
            'protocol_version': version.get('protocol_version'),
            'features': list(version.get('features') or []),
        },
        'compatibility': {
            'min_bootstrap': min_bootstrap,
            'min_dashboard': min_dashboard,
        },
        'yanked': False,
        'expires_at': _stamp(expires_at),
        'signature': signature,
    }
    if notes is not None:
        manifest['notes'] = notes
    return manifest


def _parse_time(value):
    """解析 ISO 8601；失敗時拋出 ValueError。"""
    parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def validate_manifest(manifest, *, now=None, require_signature=False):
    """檢查 manifest schema 與跨欄位一致性。

    Args:
        manifest: 已解析的 manifest 字典。
        now: 測試用的現在時間。
        require_signature: 是否要求已簽章；正式部署應設為 True。

    Returns:
        原 manifest。

    Raises:
        ValueError: Schema、識別、撤回、過期或簽章檢查失敗。
        OSError: Schema 檔無法讀取。"""
    try:
        validator_for(SCHEMA_PATH).validate(manifest)
    except ValidationError as error:
        raise ValueError(f'manifest 不符 schema：{error.message}') from error
    if manifest['worker']['release_id'] != manifest['release_id']:
        raise ValueError('worker.release_id 與 release_id 不一致')
    expected = make_release_id(manifest['worker']['commit'],
                               manifest['worker']['content_sha256'])
    if manifest['release_id'] != expected:
        raise ValueError('release_id 與 commit／content_sha256 不一致')
    if manifest['yanked']:
        raise ValueError(f"release {manifest['release_id']} 已撤回")
    if manifest['expires_at']:
        current = now or datetime.now(timezone.utc)
        if not isinstance(current, datetime):
            current = _parse_time(current)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        if _parse_time(manifest['expires_at']) <= current:
            raise ValueError(f"release {manifest['release_id']} 已過期")
    if require_signature and not manifest.get('signature'):
        raise ValueError('manifest 尚未簽章')
    signature = manifest.get('signature')
    if signature is not None:
        if not isinstance(signature, dict) or signature.get('algorithm') != SIGNATURE_ALGORITHM:
            raise ValueError('manifest 簽章格式不支援')
        if not signature.get('key_id') or not signature.get('value'):
            raise ValueError('manifest 簽章缺少 key_id 或 value')
    return manifest


def verify_archive(manifest, archive):
    """驗證壓縮檔雜湊與大小，避免傳輸後內容不一致。

    Args:
        manifest: 已驗證的 manifest。
        archive: 本機壓縮檔路徑。

    Raises:
        ValueError: 大小或 SHA-256 不符。
        OSError: 檔案無法讀取。"""
    archive = Path(archive)
    expected = manifest['archive']
    actual = _archive_info(archive)
    if actual['size'] != expected['size']:
        raise ValueError(f"archive 大小不符：預期 {expected['size']}，實際 {actual['size']}")
    if actual['sha256'] != expected['sha256']:
        raise ValueError('archive SHA-256 不符')
    return manifest


def write_manifest(path, manifest):
    """以原子替換寫入 manifest，便於後續查詢與稽核。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.manifest.', dir=str(path.parent))
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(manifest, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def read_manifest(path):
    """讀取 manifest JSON；格式錯誤時拋出 ValueError。"""
    return json.loads(Path(path).read_text(encoding='utf-8'))


def is_same_release(worker_version, manifest):
    """判斷 worker 是否已安裝 manifest 的同一份內容。

    內容雜湊優先於 release_id：文件或本機工具提交會改變 release_id，
    但不改變 worker payload；此時不應重裝。缺少內容雜湊時才退回 release_id。
    """
    if not worker_version or not manifest:
        return False
    installed = worker_version.get('content_sha256')
    expected = (manifest.get('worker') or {}).get('content_sha256')
    if installed and expected:
        return installed == expected
    return bool(worker_version.get('release_id')
                and worker_version.get('release_id') == manifest.get('release_id'))
