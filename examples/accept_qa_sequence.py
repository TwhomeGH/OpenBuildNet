"""將真實 S01 與合成序列派至 worker，核對成功／失敗報告及既有 fixture。"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from run_output import create_run_directory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from Testing.unit.test_qa_sequence import sequence_bytes


def main():
    """驗收序列 worker；結果留在指定目錄，各案例保留 task/result/report。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("peer")
    parser.add_argument("source", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("output", type=Path, nargs="?", help="新成果目錄；預設為專案 data/runs")
    args = parser.parse_args()
    args.output = create_run_directory("qa-sequence", args.output)
    print(f"Results: {args.output}", flush=True)
    summary = args.output / "acceptance.json"
    if summary.exists():
        raise SystemExit(f"Refusing to overwrite {summary}")
    measurements = []
    source = args.source.read_bytes()
    reference = json.loads(args.fixture.read_text(encoding="utf-8"))
    worker = (ROOT / "examples/qa_sequence_worker.py").read_text(encoding="utf-8")
    real = dict(width=512, height=288, frames=14, max_diff=40)
    small = dict(width=32, height=24, frames=2, max_diff=40)
    cases = [
        ("s01", source, real, False, "webp", False),
        ("wrong_size", source, {**real, "width": 640}, True, "webp", False),
        ("wrong_count", source, {**real, "frames": 15}, True, "webp", False),
        ("corrupt", b"broken", small, True, "webp", False),
        ("wrong_hash", source, real, True, "webp", True),
        ("black_border", sequence_bytes(border=5), small, True, "webp", False),
        ("gif", sequence_bytes("GIF"), {**small, "max_diff": 9}, False, "gif", False),
    ]
    for name, data, expect, failed, extension, bad_hash in cases:
        task_path = args.output / f"{name}.task.json"
        if task_path.exists():
            raise SystemExit(f"Refusing to overwrite {task_path}; choose a new output directory")
        digest = hashlib.sha256(data).hexdigest()
        task = {"input": {f"sequence.{extension}.b64": base64.b64encode(data).decode("ascii"),
                          "source.sha256": "0" * 64 if bad_hash else digest,
                          "qa.json": json.dumps({"qa": {"expect": expect}}), "qa.py": worker},
                "command": ["python3", "qa.py"], "artifact": "sequence.json", "timeout_seconds": 60}
        task_path.write_text(json.dumps(task), encoding="utf-8")
        started = time.perf_counter()
        reply = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/openbuildnet_peer.py"),
                                "submit", args.peer, str(task_path), "--platform", "linux/amd64",
                                "--output", str(args.output)], capture_output=True, timeout=120)
        result = json.loads(reply.stdout)["result"]
        report = json.loads(Path(result["artifact"]).read_text(encoding="utf-8"))
        if (reply.returncode != int(failed) or result["exit_code"] != int(failed)
                or result["status"] != ("failed" if failed else "succeeded")
                or bool(report["errors"]) != failed or report["sha256"] != digest):
            raise SystemExit(f"Unexpected result: {result}, {report}")
        if name == "s01":
            expected = reference["expect"]
            for key in ("frames", "spec", "blank_frames", "errors"):
                if report[key] != expected[key]:
                    raise SystemExit(f"Fixture mismatch: {key}: {report[key]}")
            for key in ("mean_abs_diff", "max_abs_diff"):
                if abs(report[key] - expected[key]) > reference["tolerance"]:
                    raise SystemExit(f"Fixture mismatch: {key}: {report[key]}")
            if len(report["per_frame_diff"]) != len(expected["per_frame_diff"]) or any(
                abs(a - b) > reference["tolerance"]
                for a, b in zip(report["per_frame_diff"], expected["per_frame_diff"])
            ):
                raise SystemExit("Per-frame fixture mismatch")
        if name == "black_border" and report["black_border"]["top"] != 5:
            raise SystemExit("Black border mismatch")
        if name == "gif" and report["flagged_frames"] != [{"from": 0, "to": 1, "diff": 10.0}]:
            raise SystemExit("GIF difference mismatch")
        measurement = {"case": name, "task_id": result["task_id"], "exit_code": result["exit_code"],
                       "elapsed_seconds": round(time.perf_counter() - started, 3), "report": report}
        measurements.append(measurement)
        summary.write_text(json.dumps(measurements, indent=2), encoding="utf-8")
        print(json.dumps(measurement), flush=True)


if __name__ == "__main__":
    main()
