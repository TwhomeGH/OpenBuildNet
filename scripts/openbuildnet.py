"""執行本機 OpenBuildNet 任務，並依任務 ID 查詢持久化結果。"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid

from bounded_process import run_bounded
import worker_history

IMAGE = "openbuildnet-dev:v0.1"
STATE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "OpenBuildNet" / "tasks"
MAX_LOG_BYTES = 1024 * 1024
MAX_ARTIFACT_BYTES = 8 * 1024 * 1024
MAX_INPUT_BYTES = 4 * 1024 * 1024
MAX_INPUT_FILES = 64
WORKSPACE_BYTES = 16 * 1024 * 1024


def filename(value):
    """驗證單一檔名，拒絕路徑分隔符及 Windows 保留名稱，回傳可用名稱。"""
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*(?:\.[a-zA-Z0-9_-]+)*", value):
        raise ValueError("expected a plain filename")
    if PureWindowsPath(value).is_reserved():
        raise ValueError("reserved filename")
    return value


def docker(*arguments, **options):
    """執行 Docker CLI，將非零退出交由呼叫端記錄為操作失敗。"""
    return subprocess.run(["docker", *arguments], check=True, **options)


def collect(container, name, directory):
    """有界收集單一普通產物，檢查 tar 項目後寫入新建的產物目錄。"""
    directory.mkdir()
    with tempfile.TemporaryFile() as archive:
        arguments = ["docker", "exec", container, "tar", "-C", "/tmp", "-cf", "-", name]
        returncode = run_bounded(
            arguments, archive, limit_bytes=MAX_ARTIFACT_BYTES + 65536, timeout=15,
            limit_error="artifact_limit_exceeded", merge_stderr=False,
        )
        if returncode:
            raise subprocess.CalledProcessError(returncode, arguments)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as bundle:
            member = bundle.next()
            if member is None or not member.isfile() or member.name != name or member.size > MAX_ARTIFACT_BYTES:
                raise ValueError("expected one regular artifact of at most 8 MiB")
            source = bundle.extractfile(member)
            if source is None:
                raise ValueError("could not read artifact from archive")
            with source, (directory / name).open("xb") as target:
                shutil.copyfileobj(source, target)


def run(task, *, task_id=None, execution_deadline=None):
    """執行隔離建構，保存狀態、退出碼、日誌與產物。

        Args:
            task: 文字輸入快照、命令、產物名稱及任務時限。
            task_id: 可選的預先配置 ID，供接收端在執行前發布任務。
            execution_deadline: 可選的 UTC epoch 授權期限，準備完成後再次核對。

        Returns:
            已持久保存的任務結果。執行與清理錯誤會記錄在結果中。

        Raises:
            ValueError: 任務描述或輸入快照不符合支援範圍。"""
    command = task["command"]
    timeout = task["timeout_seconds"]
    artifact = filename(task["artifact"])
    if not isinstance(command, list) or not command or not command[0] or not all(
        isinstance(arg, str) and "\0" not in arg for arg in command
    ):
        raise ValueError("command must be a nonempty argument array")
    if type(timeout) is not int or not 1 <= timeout <= 300:
        raise ValueError("timeout_seconds must be an integer from 1 to 300")
    inputs = {filename(name): contents.encode("utf-8") for name, contents in task["input"].items()}
    if len(inputs) > MAX_INPUT_FILES or sum(map(len, inputs.values())) > MAX_INPUT_BYTES:
        raise ValueError("input snapshot exceeds 64 files or 4 MiB")

    local_run = task_id is None
    task_id = task_id or uuid.uuid4().hex
    container = f"openbuildnet-{task_id}"
    directory = STATE / task_id
    directory.mkdir(parents=True)
    log_path = directory / "build.log"
    started = datetime.now(timezone.utc)
    started_monotonic = time.monotonic()
    input_bytes = sum(len(contents) for contents in inputs.values())
    result = {"task_id": task_id, "status": "running", "exit_code": None,
              "log": str(log_path), "artifact": None,
              "started_at": started.isoformat(), "input_bytes": input_bytes}
    result_path = directory / "result.json"
    if local_run:
        result.update(node="local", runner_pid=os.getpid())

    def save():
        """原子保存結果，讓 show 查詢能讀到完整狀態。"""
        pending = result_path.with_suffix(".tmp")
        pending.write_text(json.dumps(result, indent=2), encoding="utf-8")
        pending.replace(result_path)

    save()
    created = False
    try:
        with log_path.open("wb") as log:
            docker("create", "--pull", "never", "--name", container, "--network", "none",
                   "--memory", "128m", "--memory-swap", "128m",
                   "--log-driver", "none",
                   "--read-only", "--user", "65534:65534",
                   "--tmpfs", f"/tmp:rw,nosuid,nodev,size={WORKSPACE_BYTES},nr_inodes=4096,mode=1777",
                   "--cpus", "1", "--pids-limit", "32",
                   "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                   "--workdir", "/tmp", "--entrypoint", "/bin/sleep", IMAGE, "infinity",
                   stdout=subprocess.DEVNULL, stderr=log, timeout=15)
            created = True
            # tmpfs 僅在容器運行期間存在，先啟動固定程序，再複製輸入與執行任務。
            docker("start", container, stdout=log, stderr=log, timeout=15)
            for name, contents in inputs.items():
                docker("exec", "-i", container, "tee", f"/tmp/{name}", input=contents,
                       stdout=subprocess.DEVNULL, stderr=log, timeout=15)
            try:
                duration = timeout
                if execution_deadline is not None:
                    remaining = execution_deadline - time.time()
                    if remaining <= 0:
                        raise ValueError("authorization_expired")
                    duration = min(duration, remaining)

                def stop_container():
                    """輸出或時間超限時停止容器，確保中止本機連線後工作也會結束。"""
                    try:
                        docker("kill", container, capture_output=True, timeout=15)
                    except subprocess.CalledProcessError:
                        # 輸出超限到送出停止請求之間，容器可能已自行退出。
                        pass

                code = run_bounded(
                    ["docker", "exec", container, *command], log,
                    limit_bytes=MAX_LOG_BYTES, timeout=duration,
                    limit_error="log_limit_exceeded", on_abort=stop_container,
                )
            except subprocess.TimeoutExpired:
                result["status"] = "timed_out"
                if execution_deadline is not None and time.time() >= execution_deadline:
                    result["error"] = "authorization_expired"
                return result
            state = json.loads(docker("inspect", "--format", "{{json .State}}", container,
                                      capture_output=True, timeout=15).stdout)
            result["exit_code"] = code
            oom = state["OOMKilled"]
            if code == 137 and state["Running"] and not oom:
                events = docker("exec", container, "cat", "/sys/fs/cgroup/memory.events",
                                capture_output=True, text=True, timeout=5).stdout
                oom = int(dict(line.split() for line in events.splitlines())["oom_kill"]) > 0
            if oom:
                result.update(status="failed", error="memory_limit_exceeded")
            elif result["exit_code"] == 0:
                collect(container, artifact, directory / "artifacts")
                result["artifact"] = str(directory / "artifacts" / artifact)
                result["status"] = "succeeded"
            else:
                result["status"] = "failed"
                if state["Running"]:
                    # 用工作區的實際剩餘區塊判定已滿，避免僅憑任務輸出的文字歸因。
                    free = docker("exec", container, "stat", "-f", "-c", "%a", "/tmp",
                                  capture_output=True, text=True, timeout=5).stdout.strip()
                    if free == "0":
                        result["error"] = "workspace_limit_exceeded"
                    # QA 失敗仍可能產生有效報告；收集失敗不得覆蓋原始退出碼與資源錯誤。
                    try:
                        collect(container, artifact, directory / "artifacts")
                        result["artifact"] = str(directory / "artifacts" / artifact)
                    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as error:
                        result["artifact_error"] = str(error)
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as error:
        result.update(status="failed", error=str(error))
    finally:
        if created:
            try:
                docker("rm", "--force", container, capture_output=True, timeout=15)
            except (OSError, subprocess.SubprocessError) as error:
                result["cleanup_error"] = str(error)
        result["ended_at"] = datetime.now(timezone.utc).isoformat()
        result["elapsed_seconds"] = round(time.monotonic() - started_monotonic, 3)
        result.pop("runner_pid", None)
        save()
        try:
            worker_history.record(STATE, result)
        except (OSError, ValueError, KeyError) as error:
            print(f"worker history error: {error}", file=sys.stderr)
    return result


def main():
    """處理本機 run／show 指令，回報結果並以退出碼表示任務是否成功。"""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("run").add_argument("task", type=Path)
    commands.add_parser("show").add_argument("task_id")
    args = parser.parse_args()
    try:
        if args.action == "run":
            result = run(json.loads(args.task.read_text(encoding="utf-8-sig")))
        else:
            if not re.fullmatch(r"[0-9a-f]{32}", args.task_id):
                raise ValueError("invalid task ID")
            result = json.loads((STATE / args.task_id / "result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, indent=2))
    return int(args.action == "run" and result["status"] != "succeeded")


if __name__ == "__main__":
    raise SystemExit(main())
