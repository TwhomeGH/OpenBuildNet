"""透過 peer CLI 驗證兩張 S01 素材的四種預期尺寸與失敗報告回收。"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from run_output import create_run_directory


CASES = [
    ("S01_img2img_640x360_d0.55.png", [640, 360], [640, 360], "通過",
     "c6bbfd7a654cd4351f260f8a93420a06792a4233649f75bfe7927354f8aeb364"),
    ("S01_512x288_seed20261202.png", [512, 288], [640, 360], "素材尺寸不符",
     "6bc8cf84e803bbc3697ece03b1531ef1feb9cf98399772b243cb5d03f36fcf80"),
    ("S01_512x288_seed20261202.png", [512, 288], [512, 288], "通過",
     "6bc8cf84e803bbc3697ece03b1531ef1feb9cf98399772b243cb5d03f36fcf80"),
    ("S01_512x288_seed20261202.png", [512, 288], None, "素材尺寸不符",
     "6bc8cf84e803bbc3697ece03b1531ef1feb9cf98399772b243cb5d03f36fcf80"),
]


def main():
    """提交四種尺寸案例並核對狀態、退出碼與報告；任一不符即非零結束。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("peer")
    parser.add_argument("frames", type=Path)
    parser.add_argument("--output", type=Path, help="新成果目錄；預設為專案 data/runs")
    args = parser.parse_args()
    examples = Path(__file__).resolve().parent
    worker = (examples / "qa_frame_worker.py").read_text(encoding="utf-8")
    output = create_run_directory("qa-frame", args.output)
    print(f"Results: {output}", flush=True)
    for index, (filename, actual, expected, verdict, digest) in enumerate(CASES, 1):
        path = args.frames / filename
        if not path.exists():
            path = args.frames / f"{actual[0]}x{actual[1]}" / filename
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            sys.exit(f"Source file changed: {filename}")
        task = {"input": {"frame.b64": base64.b64encode(data).decode("ascii"),
                          "source.sha256": digest, "qa.py": worker},
                "command": ["python3", "qa.py"], "artifact": "frame.json",
                "timeout_seconds": 30}
        if expected is not None:
            width, height = expected
            task["input"]["qa.json"] = json.dumps({"qa": {"expect": {"width": width, "height": height}}})
        manifest = output / f"case-{index}.task.json"
        manifest.write_text(json.dumps(task), encoding="utf-8")
        reply = subprocess.run(
            [sys.executable, str(examples.parent / "scripts/openbuildnet_peer.py"),
             "submit", args.peer, str(manifest), "--platform", "linux/amd64",
             "--output", str(output)], stdout=subprocess.PIPE)
        expected_code = 0 if verdict == "通過" else 1
        if reply.returncode != expected_code:
            sys.exit(reply.stdout.decode() or f"Peer CLI exited with {reply.returncode}")
        result = json.loads(reply.stdout)["result"]
        report = json.loads(Path(result["artifact"]).read_text(encoding="utf-8"))
        expected_status = "succeeded" if expected_code == 0 else "failed"
        if (not result["task_id"] or result["status"] != expected_status
                or result["exit_code"] != expected_code or report != {
                "sha256": digest, "expected": expected or [640, 360], "actual": actual, "verdict": verdict}):
            sys.exit(f"Unexpected result for {filename}: {result}, {report}")
        print(filename, result["task_id"], report, flush=True)


if __name__ == "__main__":
    main()
