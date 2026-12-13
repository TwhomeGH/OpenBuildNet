"""唯讀整理任務副本、已驗收紀錄與可公開到本機頁面的產物索引。"""
import json
from pathlib import Path
import re
from datetime import datetime, timezone
import psutil


def live_details(result, files):
    """只查看本機執行器及日誌，禁止從歷史任務啟動連線。"""
    if result.get('status') != 'running':
        return {}
    info = {}
    try:
        start = datetime.fromisoformat(result['started_at'])
        info['duration'] = max(0, int((datetime.now(timezone.utc) - start).total_seconds()))
        if 'runner_pid' in result:
            proc = psutil.Process(int(result['runner_pid']))
            if proc.create_time() > start.timestamp() + 1:
                info['status'] = 'unknown'
    except (psutil.Error, OverflowError, ValueError, TypeError, KeyError):
        if 'runner_pid' in result:
            info['status'] = 'unknown'
    if info.get('status') == 'unknown':
        info['error'] = '無法確認本機派工程序仍在執行，遠端狀態未知。'
        info.pop('duration', None)
    elif 'log' in files:
        try:
            with files['log'].open('rb') as stream:
                stream.seek(max(0, files['log'].stat().st_size - 8192))
                lines = stream.read(8192).decode('utf-8', 'replace').strip().splitlines()
                info['last_line'] = lines[-1][-280:] if lines else ''
        except OSError:
            pass
    return info


def read_json(path):
    """讀取最多 12 MiB 的 JSON；無效或正在寫入時回傳 None。"""
    try:
        if path.stat().st_size > 12 * 1024 * 1024:
            return None
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def file_bytes(path):
    """回傳一般檔案大小；路徑不存在或不可讀時回傳 None。"""
    try:
        path = Path(path)
        return path.stat().st_size if path.is_file() else None
    except (OSError, TypeError):
        return None


class TaskIndex:
    """索引指定根目錄的任務，依 ID 去重；不接受瀏覽器提供的檔案路徑。"""

    def __init__(self, roots):
        """設定允許讀取的成果／內部狀態根目錄，不建立或更動來源。"""
        self.roots = [Path(root).resolve() for root in roots]
        self.tasks = {}

    def allowed(self, path):
        """回傳位於白名單根目錄內的實際檔案，拒絕外部連結及路徑。"""
        try:
            resolved = Path(path).resolve()
            if resolved.is_file() and any(resolved.is_relative_to(root) for root in self.roots):
                return resolved
        except (OSError, ValueError, TypeError):
            pass
        return None

    def scan(self):
        """重建任務索引，優先專案內 result.local.json；回傳列表與讀取錯誤數。"""
        tasks, acceptance, invalid = {}, {}, 0
        for root in self.roots:
            if not root.exists():
                continue
            for path in root.rglob('acceptance.json'):
                if not self.allowed(path):
                    continue
                records = read_json(path)
                if isinstance(records, list):
                    for record in records:
                        if isinstance(record, dict) and record.get('task_id'):
                            acceptance[record['task_id']] = record
        for root in self.roots:
            if not root.exists():
                continue
            for path in sorted(root.rglob('result*.json'), key=lambda p: (p.name != 'result.local.json', len(p.parts))):
                if path.name not in ('result.json', 'result.local.json') or not self.allowed(path):
                    continue
                result = read_json(path)
                if not isinstance(result, dict) or not re.fullmatch(r'[0-9a-f]{32}', str(result.get('task_id', ''))):
                    invalid += 1
                    continue
                task_id = result['task_id']
                if task_id in tasks:
                    tasks[task_id]['copies'] += 1
                    continue
                files = {'result': path}
                for key in ('log', 'artifact'):
                    target = self.allowed(result.get(key))
                    if target:
                        files[key] = target
                # 驗收案例的解包成片位於結果旁；最多向上兩層尋找，不跨批次猜測。
                for parent in [path.parent, path.parent.parent]:
                    for key, name in [('video', 'clip.mp4'), ('clip', 'clip.json'), ('qa', 'sequence.json')]:
                        candidate = self.allowed(parent / name)
                        if candidate and key not in files:
                            files[key] = candidate
                artifact = files.get('artifact')
                report = read_json(files['clip']) if 'clip' in files else None
                if not isinstance(report, dict) and artifact and artifact.name in ('frame.json', 'sequence.json'):
                    report = read_json(artifact)
                if not isinstance(report, dict):
                    report = {}
                record = acceptance.get(task_id, {})
                kind = report.get('type') or ('qa.frame' if 'actual' in report else 'qa.sequence' if 'per_frame_diff' in report else '任務')
                case = record.get('case')
                if result.get('probe') in ('APlain', 'BuildServiceProbe'):
                    kind = 'ios.ipa'
                    case = result['probe'] + (f" v{result['version']}" if result.get('version') else '')
                input_bytes = result.get('input_bytes')
                if not isinstance(input_bytes, int):
                    source_input = self.allowed(path.parent / 'input.zip')
                    input_bytes = file_bytes(source_input) if source_input else None
                tasks[task_id] = dict(id=task_id, status=result.get('status', 'unknown'),
                    exit_code=result.get('exit_code'), error=result.get('error'),
                    cleanup_error=result.get('cleanup_error'), copies=1,
                    recorded_at=datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
                    source=str(path.relative_to(root)), root=str(root), kind=kind,
                    case=case, node=record.get('target') or result.get('node') or result.get('target') or '未記錄',
                    phase=result.get('phase'), started_at=result.get('started_at'),
                    duration=record.get('end_to_end_seconds', record.get('elapsed_seconds', result.get('elapsed_seconds'))),
                    input_bytes=input_bytes, artifact_bytes=file_bytes(files.get('artifact')),
                    log_bytes=file_bytes(files.get('log')),
                    acceptance='recorded' if record else 'unknown', report=report,
                    files=files, raw=result)
                tasks[task_id].update(live_details(result, files))
        self.tasks = tasks
        return {'tasks': [self.public(task) for task in sorted(tasks.values(), key=lambda t: t['recorded_at'], reverse=True)],
                'invalid_records': invalid, 'roots': [str(root) for root in self.roots],
                'updated_at': datetime.now(timezone.utc).isoformat()}

    def public(self, task):
        """產生可序列化的唯讀任務資料，產物以固定端點提供。"""
        return {**{k: v for k, v in task.items() if k not in ('files', 'raw')},
                'files': {key: f'/api/tasks/{task["id"]}/files/{key}' for key in task['files']}}

    def detail(self, task_id):
        """回傳任務詳情及最多 1 MiB 日誌；不存在時回傳 None。"""
        task = self.tasks.get(task_id)
        if task is None:
            return None
        log = task['files'].get('log')
        text = None
        if log:
            try:
                with log.open('rb') as stream:
                    if task['status'] == 'running':
                        stream.seek(max(0, log.stat().st_size - 1024 * 1024))
                    text = stream.read(1024 * 1024).decode('utf-8', 'replace')
            except OSError:
                pass
        return {**self.public(task), 'raw': task['raw'], 'log': text,
                'log_note': '執行中，顯示最新 1 MiB。' if task['status'] == 'running' else '顯示最多 1 MiB；可下載原始檔。',
                'qa': read_json(task['files']['qa']) if 'qa' in task['files'] else None}
