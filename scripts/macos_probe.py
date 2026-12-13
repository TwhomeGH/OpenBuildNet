"""透過 SSH 將固定的 OpenBuildNet iPad 探針送到可信任的 Mac 建構。"""
import argparse
import hashlib
import json
import os
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MAC_PEER = "build-macos"
OPTIONS = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8"]
RUNS = ROOT / "data/runs/macos-probe"
TASK_NAME = re.compile(r"[0-9a-f]{32}")
ACTIVE_SECONDS = 6 * 60 * 60


def _env_int(name, default):
    """讀取非負整數環境變數；格式錯誤時保留預設值。"""
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return max(0, int(value))
    except ValueError:
        return default


def keep_limits():
    """回傳 macos-probe 的任務數與總 bytes 上限。"""
    return _env_int("OPENBUILDNET_MACOS_PROBE_KEEP_RUNS", 30), _env_int(
        "OPENBUILDNET_MACOS_PROBE_KEEP_BYTES", 1024 ** 3)


def directory_size(path):
    """遞迴計算目錄內一般檔案總大小；讀取失敗的項目略過。"""
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def task_is_active(path, now):
    """判斷 result.json 是否代表仍在執行的任務。

    只有近六小時內開始、且狀態仍為 running 的任務視為 active；超過期限
    視為中斷殘留，避免 crash 後永久佔用空間。
    """
    result = path / "result.json"
    try:
        payload = json.loads(result.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if payload.get("status") != "running":
        return False
    started = payload.get("started_at")
    if isinstance(started, str):
        try:
            when = datetime.fromisoformat(started.replace("Z", "+00:00"))
            return (now - when).total_seconds() < ACTIVE_SECONDS
        except (ValueError, TypeError):
            pass
    try:
        return (now - result.stat().st_mtime) < ACTIVE_SECONDS
    except OSError:
        return False


def prune_runs(root=RUNS, keep_runs=None, keep_bytes=None, protect=()):
    """移除最舊的 macos-probe 任務目錄，回傳清理摘要。

    只處理 32 位十六進位 task ID 目錄；目前任務、執行中任務與非任務
    目錄一律保留。刪除失敗時記錄警告並繼續下一筆，不讓建構失敗。
    """
    keep_runs = keep_limits()[0] if keep_runs is None else max(0, keep_runs)
    keep_bytes = keep_limits()[1] if keep_bytes is None else max(0, keep_bytes)
    root = Path(root)
    now = datetime.now(timezone.utc)
    if not root.is_dir():
        return [], 0, 0
    protected = {Path(path).resolve() for path in protect}
    tasks = []
    for entry in root.iterdir():
        try:
            if entry.is_dir() and TASK_NAME.fullmatch(entry.name):
                tasks.append((entry.stat().st_mtime, entry, directory_size(entry)))
        except OSError:
            continue
    tasks.sort(key=lambda item: item[0])
    total = sum(item[2] for item in tasks)
    removed = []
    for _, path, size in tasks:
        if len(tasks) - len(removed) <= keep_runs and total <= keep_bytes:
            break
        if path.resolve() in protected or task_is_active(path, now):
            continue
        try:
            shutil.rmtree(path)
        except OSError as error:
            print(f"略過 macos-probe 清理 {path.name}: {error}", flush=True)
            continue
        removed.append((path, size))
        total -= size
    return removed, len(tasks) - len(removed), total


def prune_remote(ssh, keep, protect=()):
    """清理 Mac 上較舊的建構任務目錄，保留最新 N 個。

    遠端任務目錄含 SwiftPM `.build` 快取，可能遠大於 Windows 下載的
    IPA。只處理 32 位十六進位名稱；`protect` 中的任務不刪除。清理失敗
    只回報警告，不影響已完成的建構。
    """
    keep = max(0, int(keep))
    pattern = "|".join(sorted(str(item) for item in protect if TASK_NAME.fullmatch(str(item))))
    guard = f'case "$name" in {pattern}) continue ;; esac' if pattern else ""
    script = f"""root="$HOME/OpenBuildNet/macos-probe"
[ -d "$root" ] || exit 0
cd "$root" || exit 0
keep={keep}
count=0
for path in $(ls -1dt */ 2>/dev/null); do
    name=${{path%/}}
    printf '%s\\n' "$name" | grep -Eq '^[0-9a-f]{{32}}$' || continue
    count=$((count+1))
    [ "$count" -le "$keep" ] && continue
    {guard}
    rm -rf "$path" && echo "REMOVED $name"
done
"""
    try:
        result = subprocess.run(ssh + [script], capture_output=True, text=True,
                                timeout=60, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"遠端 macos-probe 清理失敗：{error}", flush=True)
        return []
    if result.returncode != 0:
        print(f"遠端 macos-probe 清理失敗（exit {result.returncode}）", flush=True)
        return []
    return [line.split(" ", 1)[1] for line in result.stdout.splitlines()
            if line.startswith("REMOVED ")]


def main():
    """部署單次建構腳本，保留每次日誌，驗證 IPA 雜湊與封裝。"""
    parser = argparse.ArgumentParser(description=__doc__)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--control", action="store_true", help="只建構無相依的 APlain 對照")
    variants.add_argument("--v2", action="store_true", help="建構工作階段與工具鏈探針")
    variants.add_argument("--v3", action="store_true", help="建構 PIF 與相依圖探針")
    variants.add_argument("--v4", action="store_true", help="建構目標選擇與相依閉包探針")
    variants.add_argument("--v51", action="store_true", help="建構 LAN 單筆預覽提交版")
    variants.add_argument("--v6", action="store_true", help="建構唯讀 SDK／工具鏈探針")
    parser.add_argument("--reuse-library", type=uuid.UUID, help="沿用指定 Mac 函式庫試編任務的 SwiftPM 快取")
    args = parser.parse_args()
    version = "6" if args.v6 else "5.1.3" if args.v51 else 4 if args.v4 else 3 if args.v3 else 2 if args.v2 else 1
    name = "APlain" if args.control else "BuildServiceProbe"
    task = uuid.uuid4().hex
    dest = ROOT / "data/runs/macos-probe" / task
    RUNS.mkdir(parents=True, exist_ok=True)
    removed, kept, total = prune_runs(RUNS, protect=[dest])
    if removed:
        freed = sum(size for _, size in removed)
        print(f"已清理 {len(removed)} 個舊 macos-probe 任務（{freed / 1024 / 1024:.1f} MiB）；"
              f"目前保留 {kept} 個、{total / 1024 / 1024:.1f} MiB", flush=True)
    dest.mkdir()
    remote = "OpenBuildNet/macos-probe/" + task
    peer = MAC_PEER
    ssh = ["ssh", "-T", *OPTIONS, peer]
    remote_limit = _env_int("OPENBUILDNET_MACOS_PROBE_KEEP_REMOTE", 5)
    remote_protect = [args.reuse_library.hex] if args.reuse_library else []
    removed_remote = prune_remote(ssh, remote_limit, remote_protect)
    if removed_remote:
        print(f"已清理 {len(removed_remote)} 個舊遠端 macos-probe 任務", flush=True)
    print(dest, flush=True)
    src = ROOT / "examples/ipad-build-service"
    package = dest / "input.zip"
    if args.control:
        with zipfile.ZipFile(package, "w") as bundle:
            bundle.write(src / "ProbeApp.swift", "APlain.swiftpm/ProbeApp.swift")
            bundle.writestr("APlain.swiftpm/ContentView.swift",
                            'import SwiftUI\nstruct ContentView: View {\n'
                            '    var body: some View { Text("APlain · App 已啟動") }\n}\n')
    else:
        with zipfile.ZipFile(package, "w") as bundle:
            prefix = name + ".swiftpm/"
            bundle.write(src / "MacProbeManifest.swift", prefix + "Package.swift")
            bundle.write(src / "MacProbe.resolved", prefix + "Package.resolved")
            view = "V6" if args.v6 else "V4" if args.v51 else f"V{version}" if version != 1 else "Sources/IPadBuildServiceProbe"
            files = sorted((src / view).glob("*.swift"))
            if args.v4 or args.v51 or args.v6:
                files.extend(src / "V3" / leaf for leaf in ("ContentView.swift", "WorkspaceProbe.swift", "ToolchainProbe.swift"))
            if args.v51:
                files.append(src / "V51/LANSubmission.swift")
            elif args.v3 or args.v4 or args.v6:
                files.append(src / "Offline/SubmissionPanel.swift")
            for file in [src / "ProbeApp.swift", *files]:
                bundle.write(file, prefix + "Sources/IPadBuildServiceProbe/" + file.name)
    script = Path(__file__).with_name("macos_probe.sh").read_bytes().replace(b"\r\n", b"\n")
    env = ""
    if args.reuse_library:
        cache = f"OpenBuildNet/macos-probe/{args.reuse_library.hex}/LibraryProbe/.build"
        env = f'OBN_SCRATCH="$HOME/{cache}" '
    start = time.monotonic()
    log_path = dest / "build.log"
    result: dict[str, object] = dict(task_id=task, node=peer, probe=name, version=version, exit_code=None,
                                     started_at=datetime.now(timezone.utc).isoformat(), runner_pid=os.getpid(),
                                     log=str(log_path), status="running", artifact=None,
                                     input_sha256=hashlib.sha256(package.read_bytes()).hexdigest())

    def publish(phase):
        result["phase"] = phase
        temp = dest / "state.tmp"
        temp.write_text(json.dumps(result, indent=2), encoding="utf-8")
        temp.replace(dest / "result.json")

    try:
        with log_path.open("wb") as log:
            publish("deploy")
            subprocess.run(ssh + [f"mkdir -p OpenBuildNet/macos-probe && mkdir {remote} && cat > {remote}/worker.sh"],
                           input=script, stderr=log, check=True)
            publish("build")
            job = subprocess.run(ssh + [f"cd {remote} && {env}/bin/bash worker.sh {name}"],
                                 input=package.read_bytes(), stdout=log, stderr=subprocess.STDOUT)
        result["exit_code"] = job.returncode
        if job.returncode == 0:
            publish("download")
            ipa = dest / (name + "-unsigned.ipa")
            subprocess.run(["scp", *OPTIONS, f"{peer}:{remote}/unsigned.ipa", str(ipa)], check=True)
            publish("verify")
            digest = hashlib.sha256(ipa.read_bytes()).hexdigest()
            if "IPA_SHA256=" + digest not in (dest / "build.log").read_text(errors="replace"):
                raise ValueError("IPA SHA-256 不符")
            with zipfile.ZipFile(ipa) as bundle:
                if bundle.testzip() or not any(p.endswith(".app/Info.plist") for p in bundle.namelist()):
                    raise ValueError("IPA 結構錯誤")
            result.update(status="succeeded", artifact=str(ipa), sha256=digest)
        else:
            result["status"] = "failed"
    except (Exception, KeyboardInterrupt) as error:
        result.update(status="failed", error=str(error) or type(error).__name__,
                      exit_code=getattr(error, "returncode", 1))
        raise
    finally:
        result.pop("runner_pid", None)
        result.update(ended_at=datetime.now(timezone.utc).isoformat(),
                      elapsed_seconds=round(time.monotonic() - start, 2))
        publish("done" if result["status"] == "succeeded" else result.get("phase", "deploy"))
        try:
            removed, kept, total = prune_runs(RUNS, protect=[dest])
            if removed:
                freed = sum(size for _, size in removed)
                print(f"已清理 {len(removed)} 個舊 macos-probe 任務（{freed / 1024 / 1024:.1f} MiB）；"
                      f"目前保留 {kept} 個、{total / 1024 / 1024:.1f} MiB", flush=True)
            limit_runs, limit_bytes = keep_limits()
            if kept > limit_runs or total > limit_bytes:
                print(f"警告：macos-probe 仍有 {kept} 個任務、{total / 1024 / 1024:.1f} MiB；"
                      f"上限 {limit_runs} 個、{limit_bytes / 1024 / 1024:.1f} MiB", flush=True)
            remote_limit = _env_int("OPENBUILDNET_MACOS_PROBE_KEEP_REMOTE", 5)
            remote_protect = [task]
            if args.reuse_library:
                remote_protect.append(args.reuse_library.hex)
            removed_remote = prune_remote(ssh, remote_limit, remote_protect)
            if removed_remote:
                print(f"已清理 {len(removed_remote)} 個舊遠端 macos-probe 任務", flush=True)
        except OSError as error:
            print(f"macos-probe 清理失敗：{error}", flush=True)
    print((dest / "build.log").read_text(errors="replace")[-1500:])
    return job.returncode


if __name__ == "__main__":
    raise SystemExit(main())
