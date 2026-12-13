"""透過 SSH 將固定的 OpenBuildNet iPad 探針送到可信任的 Mac 建構。"""
import argparse
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MAC_PEER = "build-macos"
OPTIONS = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8"]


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
    dest.mkdir(parents=True)
    remote = "OpenBuildNet/macos-probe/" + task
    peer = MAC_PEER
    ssh = ["ssh", "-T", *OPTIONS, peer]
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
    result = dict(task_id=task, node=peer, probe=name, version=version, exit_code=None,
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
    print((dest / "build.log").read_text(errors="replace")[-1500:])
    return job.returncode


if __name__ == "__main__":
    raise SystemExit(main())
