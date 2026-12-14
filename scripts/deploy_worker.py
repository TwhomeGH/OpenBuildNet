"""封裝、部署與回滾 worker 程式；以 releases/current 符號連結原子切換並驗證版本。"""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

import nodes_config
import release_manifest
import version_info

ROOT = Path(__file__).resolve().parents[1]
REMOTE_BASE = '$HOME/.local/share/openbuildnet'
CODE_FILES = version_info.WORKER_FILES
DEFAULT_SIGNING_KEY = ROOT / 'data' / 'release-signing-key.pem'
DEFAULT_PUBLIC_KEY = ROOT / 'config' / 'release-public-key.pem'
SIGNING_KEY_ID = 'ed25519-20261204'
SSH_OPTIONS = ('-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes')
ALIAS = re.compile(r'[a-zA-Z0-9_][a-zA-Z0-9_.@-]*')


def release_name(version, now=None):
    """以 UTC 時間與 commit 前七碼組成唯一的 release 名稱。"""
    stamp = (now or datetime.now(timezone.utc)).strftime('%Y%m%dT%H%M%SZ')
    commit = (version.get('commit') or 'unknown')[:7]
    return f'{stamp}-{commit}'


def local_time(value):
    """把 manifest 的 UTC 時間轉成執行端本地時間並附 UTC 偏移。"""
    if not value:
        return '未知'
    local = datetime.fromisoformat(str(value)).astimezone()
    offset = local.utcoffset() or timedelta(0)
    total = int(offset.total_seconds())
    sign = '+' if total >= 0 else '-'
    hours, remainder = divmod(abs(total), 3600)
    minutes = remainder // 60
    return f'{local:%Y/%m/%d %H:%M:%S}（本地 UTC{sign}{hours:02d}:{minutes:02d}）'


def package_release(root=ROOT, now=None, *, signing_key=DEFAULT_SIGNING_KEY,
                    public_key=DEFAULT_PUBLIC_KEY, key_id=SIGNING_KEY_ID):
    """建立扁平 release payload（程式檔、schemas、version.json）與簽章 manifest。

    Args:
        root: repo 根目錄。
        now: 測試用的固定時間。
        signing_key: Ed25519 私鑰；None 表示明確產生未簽章包（僅測試／離線檢查）。
        public_key: 用來立即驗證簽章的 Ed25519 公鑰。
        key_id: 寫入 manifest signature 的金鑰識別。

    Returns:
        包含 name、bundle、payload、archive、manifest 與簽章檔案路徑的字典。"""
    version = version_info.read_version(root / 'scripts')
    if not version.get('commit'):
        raise SystemExit('無法從 git 取得版本；請在 git 工作樹內打包。')
    name = release_name(version, now)
    bundle = root / 'data' / 'runs' / f'{name}-worker-release'
    payload = bundle / 'payload'
    payload.mkdir(parents=True, exist_ok=True)
    for code in CODE_FILES:
        shutil.copy2(root / 'scripts' / code, payload / code)
    shutil.copytree(root / 'schemas', payload / 'schemas', dirs_exist_ok=True)
    digest = version.get('content_sha256') or version_info.source_digest(root)
    release_id = release_manifest.make_release_id(version['commit'], digest)
    stamped = version_info.write_version(payload, root, release_id=release_id,
                                         content_sha256=digest)
    archive = bundle / 'release.tar.gz'
    subprocess.run(['tar', '-czf', str(archive), '-C', str(payload), '.'], check=True)
    manifest = release_manifest.build_manifest(
        release_id, stamped, digest, archive, created_at=now)
    canonical_path = signature_path = None
    if signing_key is not None:
        signing_key = Path(signing_key)
        if not signing_key.is_file():
            raise SystemExit(f'缺少簽章私鑰：{signing_key}；先依文件產生金鑰。')
        release_manifest.sign_manifest(manifest, signing_key, key_id=key_id)
        canonical_path = bundle / 'manifest.canonical.json'
        canonical_path.write_bytes(release_manifest.canonical_payload(manifest))
        signature_path = bundle / 'manifest.signature.bin'
        signature_path.write_bytes(base64.b64decode(manifest['signature']['value']))
        release_manifest.verify_manifest(manifest, public_key)
        release_manifest.validate_manifest(manifest, require_signature=True)
    else:
        release_manifest.validate_manifest(manifest)
    manifest_path = bundle / 'manifest.json'
    release_manifest.write_manifest(manifest_path, manifest)
    return {'name': name, 'bundle': bundle, 'payload': payload,
            'archive': archive, 'manifest_path': manifest_path,
            'canonical_path': canonical_path, 'signature_path': signature_path,
            'public_key_path': Path(public_key) if signing_key is not None else None,
            'manifest': manifest, 'version': stamped}


class RemoteScriptError(RuntimeError):
    """遠端腳本失敗，保留 stdout 以便判斷是否已完成切換。"""

    def __init__(self, message, output):
        super().__init__(message)
        self.output = output


class SshTransport:
    """以管理用 SSH 別名上傳壓縮檔並執行遠端腳本。"""

    def __init__(self, peer, timeout=180):
        if not ALIAS.fullmatch(peer):
            raise ValueError('expected an SSH host alias or user@host')
        self.peer = peer
        self.timeout = timeout

    def upload(self, local, name):
        """上傳壓縮檔到遠端家目錄。"""
        subprocess.run(['scp', '-q', str(local), f'{self.peer}:{name}'],
                       check=True, timeout=120)

    def script(self, text):
        """以 stdin 傳送 bash 腳本並回傳 stdout；失敗時帶回已產生的輸出。

        使用 bytes 傳送，避免 Windows 文字模式把換行轉成 CRLF；
        遠端 bash 會把多餘的 \\r 當成語法錯誤。"""
        result = subprocess.run(
            ['ssh', *SSH_OPTIONS, '--', self.peer, 'bash', '-s'],
            input=text.encode('utf-8'), capture_output=True,
            timeout=self.timeout, check=False,
        )
        stdout = result.stdout.decode('utf-8', 'replace')
        stderr = result.stderr.decode('utf-8', 'replace')
        if result.returncode != 0:
            raise RemoteScriptError(
                f'遠端腳本失敗（退出碼 {result.returncode}）：{stderr.strip()}',
                stdout,
            )
        return stdout


def install_script(name, remote_archive, *, remote_manifest=None,
                   remote_canonical=None, remote_signature=None, remote_public_key=None,
                   release_id=None, archive_sha256=None):
    """產生首次或後續安裝的遠端腳本：驗證簽章與包體、遷移舊檔、切換並重啟。

    Args:
        name: release 名稱。
        remote_archive: 已上傳到遠端家目錄的壓縮檔名稱。
        remote_manifest: 已上傳的 manifest 名稱；提供時會複製到 release 目錄。
        remote_canonical: 已上傳的 canonical manifest 名稱。
        remote_signature: 已上傳的原始 Ed25519 簽章名稱。
        remote_public_key: 首次安裝要放進 trust 目錄的公鑰名稱。
        release_id: 預期的 release_id；提供時核對 version.json。
        archive_sha256: 預期的壓縮檔 SHA-256；提供時先驗證。"""
    files = ' '.join(shlex.quote(code) for code in CODE_FILES)
    checks = ''
    if archive_sha256:
        checks += (f'''actual=$(sha256sum "$HOME/{remote_archive}" | awk '{{print $1}}')
test "$actual" = {shlex.quote(archive_sha256)}
''')
    verify = ''
    if remote_canonical or remote_signature:
        if not (remote_canonical and remote_signature and remote_public_key):
            raise ValueError('簽章驗證需要 canonical、signature 與 public key')
        verify = (f'''trust="$base/trust/release-public-key.pem"
if [ -f "$trust" ]; then key="$trust"; else key="$HOME/{shlex.quote(remote_public_key)}"; fi
command -v openssl >/dev/null
openssl pkeyutl -verify -pubin -inkey "$key" -rawin -in "$HOME/{shlex.quote(remote_canonical)}" -sigfile "$HOME/{shlex.quote(remote_signature)}"
mkdir -p "$base/trust"
if [ ! -f "$trust" ]; then cp "$key" "$trust"; fi
''')
    identity = ''
    if release_id:
        identity += (f'''"$py" -c 'import json,sys; d=json.load(open(sys.argv[1])); '''
                     f'''raise SystemExit(0 if d.get("release_id")==sys.argv[2] else 1)' '''
                     f'''"$release/version.json" {shlex.quote(release_id)}
''')
    if remote_manifest:
        identity += (f'''test -f "$HOME/{remote_manifest}"
cp "$HOME/{remote_manifest}" "$release/manifest.json"
''')
    return f"""set -eu
base={REMOTE_BASE}
release="$base/releases/{name}"
case "$release" in "$base"/releases/*) ;; *) echo "unsafe release path" >&2; exit 1 ;; esac
py="$base/contracts-venv/bin/python"
[ -x "$py" ] || py=python
{checks}{verify}mkdir -p "$base/releases"
rm -rf "$release"
mkdir -p "$release"
tar -xzf "$HOME/{remote_archive}" -C "$release"
test -f "$release/version.json"
{identity}legacy="$base/releases/legacy-{name}"
for f in {files}; do
  if [ -e "$base/$f" ] && [ ! -L "$base/$f" ]; then
    mkdir -p "$legacy"
    mv "$base/$f" "$legacy/$f"
  fi
done
if [ -e "$base/version.json" ] && [ ! -L "$base/version.json" ]; then
  mkdir -p "$legacy"
  mv "$base/version.json" "$legacy/version.json"
fi
if [ -e "$base/schemas" ] && [ ! -L "$base/schemas" ]; then
  mkdir -p "$legacy"
  mv "$base/schemas" "$legacy/schemas"
fi
if [ -d "$legacy" ] && [ ! -f "$legacy/version.json" ]; then
  printf '%s\\n' '{{"commit": null, "dirty": null, "built_at": null, "source": "legacy"}}' > "$legacy/version.json"
fi
PYTHONPATH="$release" "$py" -c 'import openbuildnet_peer'
for f in {files}; do ln -sfn "releases/current/$f" "$base/$f"; done
ln -sfn releases/current/schemas "$base/schemas"
previous=$(readlink "$base/releases/current" 2>/dev/null || true)
echo "__PREVIOUS__$previous"
ln -sfn "{name}" "$base/releases/current.tmp"
mv -T "$base/releases/current.tmp" "$base/releases/current"
monitor="skipped"
if systemctl --user is-enabled openbuildnet-monitor.service >/dev/null 2>&1; then
  if systemctl --user restart openbuildnet-monitor.service; then monitor="restarted"; else monitor="failed"; fi
fi
echo "__MONITOR__$monitor"
echo "__INSTALLED__{name}"
"""


def switch_script(target):
    """切換 releases/current 並重啟監看服務。"""
    return f"""set -eu
base={REMOTE_BASE}
ln -sfn "{target}" "$base/releases/current.tmp"
mv -T "$base/releases/current.tmp" "$base/releases/current"
monitor="skipped"
if systemctl --user is-enabled openbuildnet-monitor.service >/dev/null 2>&1; then
  if systemctl --user restart openbuildnet-monitor.service; then monitor="restarted"; else monitor="failed"; fi
fi
echo "__MONITOR__$monitor"
echo "__SWITCHED__{target}"
"""


def _release_id(value):
    """把 ``releases/<id>`` 或 ``<id>`` 正規化為 release 名稱。"""
    return Path(value).name if value else None


def _marker(output, prefix):
    """從遠端腳本輸出取出單行標記值。"""
    for line in (output or '').splitlines():
        if line.startswith(prefix):
            return line[len(prefix):].strip() or None
    return None


def capabilities(transport):
    """透過實際接收入口取得 capabilities，確認切換後的程式可執行。"""
    script = f"""set -eu
base={REMOTE_BASE}
py="$base/contracts-venv/bin/python"
[ -x "$py" ] || py=python
printf '%s' '{{"operation":"capabilities"}}' | "$py" -B "$base/openbuildnet_peer.py" receive
"""
    reply = json.loads(transport.script(script))
    if not isinstance(reply, dict) or 'worker_version' not in reply:
        raise ValueError('worker 回覆缺少 worker_version')
    return reply


def _prepare_release(root=ROOT, allow_dirty=False, now=None):
    """檢查工作樹並封裝一次，供單節點與批次共用。"""
    version = version_info.read_version(root / 'scripts')
    if version.get('dirty') and not allow_dirty:
        raise SystemExit('本機 worker 程式或 schemas 有未提交變更；先提交或加 --allow-dirty。')
    return package_release(root, now)


def deploy_release(peer, release, *, transport=None, force=False):
    """把已封裝的 release 部署到單一 worker，驗證失敗時回滾。

    Args:
        peer: 管理用 SSH 別名。
        release: package_release 的結果；批次時可重複使用。
        transport: 測試可注入的傳輸物件。
        force: 即使 worker 已在同一 release 仍重新安裝。

    Returns:
        部署成功的 release 資訊；已是最新時帶 ``skipped=True``。

    Raises:
        SystemExit: 部署後版本／協定不符且已回滾。"""
    transport = transport or SshTransport(peer)
    manifest = release['manifest']
    release_id = manifest['release_id']
    remote_archive = f'openbuildnet-{release["name"]}.tar.gz'
    remote_manifest = f'openbuildnet-{release["name"]}.manifest.json'
    remote_canonical = f'openbuildnet-{release["name"]}.manifest.payload'
    remote_signature = f'openbuildnet-{release["name"]}.manifest.signature'
    remote_public_key = f'openbuildnet-{release["name"]}.public-key.pem'
    if (not manifest.get('signature') or not release.get('canonical_path')
            or not release.get('signature_path') or not release.get('public_key_path')):
        raise SystemExit('release 缺少簽章檔，拒絕部署；請用 package_release 簽章。')
    release_manifest.verify_manifest(manifest, release['public_key_path'])
    if not force:
        try:
            current = capabilities(transport).get('worker_version') or {}
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
            current = {}
        if release_manifest.is_same_release(current, manifest):
            return {**release, 'skipped': True, 'current': current}
    transport.upload(release['archive'], remote_archive)
    transport.upload(release['canonical_path'], remote_canonical)
    transport.upload(release['signature_path'], remote_signature)
    transport.upload(release['manifest_path'], remote_manifest)
    transport.upload(release['public_key_path'], remote_public_key)
    try:
        output = transport.script(install_script(
            release['name'], remote_archive, remote_manifest=remote_manifest,
            remote_canonical=remote_canonical, remote_signature=remote_signature,
            remote_public_key=remote_public_key,
            release_id=release_id, archive_sha256=manifest['archive']['sha256']))
    except RemoteScriptError as error:
        previous = _release_id(_marker(error.output, '__PREVIOUS__'))
        if previous:
            try:
                transport.script(switch_script(Path(previous).name))
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
        raise SystemExit(f'安裝腳本失敗：{error}；已嘗試回滾到 {previous or "無"}。')
    previous = _release_id(_marker(output, '__PREVIOUS__'))
    monitor = _marker(output, '__MONITOR__')
    transport.script(
        f'rm -f "$HOME/{remote_archive}" "$HOME/{remote_manifest}" '
        f'"$HOME/{remote_canonical}" "$HOME/{remote_signature}" "$HOME/{remote_public_key}"')
    if monitor == 'failed':
        print('警告：monitor 服務重啟失敗，請手動重啟 openbuildnet-monitor.service。',
              file=sys.stderr)
    try:
        remote = capabilities(transport)['worker_version']
        mismatch = remote.get('release_id') != release_id
        protocol_mismatch = remote.get('protocol_version') != manifest['worker']['protocol_version']
        reported = remote.get('release_id') or remote.get('commit')
        reported_protocol = remote.get('protocol_version')
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        mismatch, protocol_mismatch = True, True
        reported, reported_protocol = f'無法讀取（{error}）', '未知'
    if mismatch or protocol_mismatch:
        if previous:
            transport.script(switch_script(previous))
        raise SystemExit(
            f"部署後版本不符：預期 {release_id}（協定 {manifest['worker']['protocol_version']}），"
            f"worker 回報 {reported}（協定 {reported_protocol}）；已回滾到 {previous or '無'}。")
    return release


def deploy(peer, *, transport=None, root=ROOT, allow_dirty=False, force=False, now=None,
           release=None):
    """封裝並部署到單一 worker；批次時可傳入共用的 release。"""
    release = release or _prepare_release(root, allow_dirty, now)
    return deploy_release(peer, release, transport=transport, force=force)


def _error_message(error):
    """取出 SystemExit 的字串訊息，否則用一般例外文字。"""
    if isinstance(error, SystemExit) and isinstance(error.code, str):
        return error.code
    return str(error)


def deploy_all(peers, *, root=ROOT, allow_dirty=False, force=False, now=None,
               transport_factory=None):
    """封裝一次並逐節點部署；單一節點失敗不中止其他節點。

    Returns:
        (release, results)；results 每項含 peer、status 與 message。"""
    release = _prepare_release(root, allow_dirty, now)
    factory = transport_factory or SshTransport
    results = []
    for peer in peers:
        try:
            result = deploy_release(peer, release, transport=factory(peer), force=force)
            status = 'skipped' if result.get('skipped') else 'deployed'
            message = '已是最新' if status == 'skipped' else '已部署'
        except (SystemExit, OSError, ValueError, RuntimeError,
                subprocess.SubprocessError) as error:
            status, message = 'failed', _error_message(error)
        results.append({'peer': peer, 'status': status,
                        'release_id': release['manifest']['release_id'],
                        'message': message})
    return release, results


def rollback(peer, *, transport=None):
    """切換到最近一個不是目前版本的 release，並確認接收入口可用。"""
    transport = transport or SshTransport(peer)
    script = f"""set -eu
base={REMOTE_BASE}
current=$(readlink "$base/releases/current")
current=${{current##*/}}
target=""
for id in $(ls -1 "$base/releases" | grep -vEx 'current|current[.]tmp|legacy-.*' | sort -r); do
  if [ "$id" != "$current" ]; then target="$id"; break; fi
done
[ -n "$target" ] || {{ echo "__NO_PREVIOUS__"; exit 1; }}
ln -sfn "$target" "$base/releases/current.tmp"
mv -T "$base/releases/current.tmp" "$base/releases/current"
if systemctl --user is-enabled openbuildnet-monitor.service >/dev/null 2>&1; then
  systemctl --user restart openbuildnet-monitor.service
fi
echo "__ROLLED_BACK__$target"
"""
    output = transport.script(script)
    if '__NO_PREVIOUS__' in output:
        raise SystemExit('沒有可回滾的 release。')
    target = _marker(output, '__ROLLED_BACK__')
    if not target:
        raise SystemExit('回滾腳本未回報目標版本。')
    capabilities(transport)
    return target


def rollback_all(peers, *, transport_factory=None):
    """逐節點回滾；單一節點失敗不中止其他節點。"""
    factory = transport_factory or SshTransport
    results = []
    for peer in peers:
        try:
            target = rollback(peer, transport=factory(peer))
            results.append({'peer': peer, 'status': 'rolled_back', 'target': target,
                            'message': f'已切換到 {target}'})
        except (SystemExit, OSError, ValueError, RuntimeError,
                subprocess.SubprocessError) as error:
            results.append({'peer': peer, 'status': 'failed', 'target': None,
                            'message': _error_message(error)})
    return results


def main():
    """CLI：package／deploy／rollback，失敗時回傳 2。"""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('package')
    deploy_parser = commands.add_parser('deploy')
    deploy_parser.add_argument('peer', nargs='?')
    deploy_parser.add_argument('--all', action='store_true',
                               help='部署 config/dashboard.toml 的全部節點')
    deploy_parser.add_argument('--config', default=str(nodes_config.CONFIG))
    deploy_parser.add_argument('--allow-dirty', action='store_true')
    deploy_parser.add_argument('--force', action='store_true',
                               help='即使 worker 已是同一 release 也重新部署')
    rollback_parser = commands.add_parser('rollback')
    rollback_parser.add_argument('peer', nargs='?')
    rollback_parser.add_argument('--all', action='store_true',
                                 help='回滾 config/dashboard.toml 的全部節點')
    rollback_parser.add_argument('--config', default=str(nodes_config.CONFIG))
    args = parser.parse_args()
    try:
        if args.action == 'package':
            release = package_release()
            print(json.dumps({key: str(value) if isinstance(value, Path) else value
                              for key, value in release.items()}, ensure_ascii=False, indent=2))
            return 0
        if args.action == 'deploy':
            peers = nodes_config.command_peers(args.peer, args.all, args.config)
            if args.all:
                release, results = deploy_all(
                    peers, allow_dirty=args.allow_dirty, force=args.force)
                print(f"release {release['manifest']['release_id']}（{len(peers)} 節點）")
                labels = {'deployed': '已部署', 'skipped': '略過', 'failed': '失敗'}
                width = max(len(item['peer']) for item in results)
                for item in results:
                    print(f"{item['peer']:<{width}}  {labels[item['status']]:<3}  "
                          f"{item['message']}")
                print(f"封裝時間：{local_time(release['manifest']['worker']['built_at'])}；"
                      f"目錄名 {release['name']} 使用 UTC。")
                return 1 if any(item['status'] == 'failed' for item in results) else 0
            release = deploy(peers[0], allow_dirty=args.allow_dirty, force=args.force)
            if release.get('skipped'):
                print(f"worker 已在 {release['manifest']['release_id']}；略過部署"
                      '（--force 可重裝）。')
            else:
                print(f"已部署 {release['name']} 到 {peers[0]}；版本 "
                      f"{release['version']['commit']}，release "
                      f"{release['manifest']['release_id']}。")
                print(f"封裝時間：{local_time(release['manifest']['worker']['built_at'])}；"
                      f"目錄名 {release['name']} 使用 UTC。")
            return 0
        if args.action == 'rollback':
            peers = nodes_config.command_peers(args.peer, args.all, args.config)
            if args.all:
                results = rollback_all(peers)
                labels = {'rolled_back': '已回滾', 'failed': '失敗'}
                width = max(len(item['peer']) for item in results)
                for item in results:
                    print(f"{item['peer']:<{width}}  {labels[item['status']]:<3}  "
                          f"{item['message']}")
                return 1 if any(item['status'] == 'failed' for item in results) else 0
            print(f'已回滾：{rollback(peers[0])}')
            return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    sys.exit(main())
