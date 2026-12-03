"""唯讀整理任務副本、已驗收紀錄與可公開到本機頁面的產物索引。"""
import json
from pathlib import Path
import re
from datetime import datetime, timezone


def read_json(path):
    """讀取最多 12 MiB 的 JSON；無效或正在寫入時回傳 None。"""
    try:
        if path.stat().st_size > 12 * 1024 * 1024:
            return None
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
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
                tasks[task_id] = dict(id=task_id, status=result.get('status', 'unknown'),
                    exit_code=result.get('exit_code'), error=result.get('error'),
                    cleanup_error=result.get('cleanup_error'), copies=1,
                    recorded_at=datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
                    source=str(path.relative_to(root)), root=str(root), kind=kind,
                    case=record.get('case'), node=record.get('target', '未記錄'),
                    duration=record.get('end_to_end_seconds', record.get('elapsed_seconds')),
                    acceptance='recorded' if record else 'unknown', report=report,
                    files=files, raw=result)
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
                    text = stream.read(1024 * 1024).decode('utf-8', 'replace')
            except OSError:
                pass
        return {**self.public(task), 'raw': task['raw'], 'log': text,
                'log_note': '顯示最多 1 MiB；可下載原始檔。',
                'qa': read_json(task['files']['qa']) if 'qa' in task['files'] else None}
