"""比較 Windows Docker 與 Arch 的小型媒體任務，保存逐次結果與成片。"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import shutil
from run_output import create_run_directory

ROOT = Path(__file__).resolve().parents[1]


def main():
    """以同一素材驗收運鏡、編碼及反例；結果留在新的指定目錄中。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("peer")
    parser.add_argument("production", type=Path)
    parser.add_argument("output", type=Path, nargs="?", help="新成果目錄；預設為專案 data/runs")
    args = parser.parse_args()
    args.output = create_run_directory("clip", args.output)
    print(f"Results: {args.output}", flush=True)
    fixtures = args.production / "Studio/Tools/qa"
    template = json.loads((fixtures / "tasks/clip.render25d.example.json").read_text(encoding="utf-8"))
    expected = json.loads((fixtures / "fixtures/render25d/S20_expected.json").read_text(encoding="utf-8"))
    still = (fixtures / "fixtures/render25d/S20_still.png").read_bytes()
    sequence = (args.production / "EXP-01/Outputs/Video/S01/S01_svd_512x288_14f.webp").read_bytes()
    render = {"type": "clip.render25d", "clip": template["clip"]}
    encode = {"type": "clip.encode", "frames": 14,
              "clip": {"width": 512, "height": 288, "fps": 6, "crf": 18}}
    cases = [(f"render{index}", render, still, False) for index in range(1, 4)]
    cases += [("encode", encode, sequence, False),
              ("odd_size", {**render, "clip": {**render["clip"], "width": 639}}, still, True),
              ("bad_hash", render, still, True)]
    records = []
    for name, spec, data, failure in cases:
        digest = hashlib.sha256(data).hexdigest()
        task = {"input": {"media.b64": base64.b64encode(data).decode("ascii"),
                          "source.sha256": "0" * 64 if name == "bad_hash" else digest,
                          "clip-spec.json": json.dumps(spec),
                          "clip_worker.py": (ROOT / "examples/clip_worker.py").read_text(encoding="utf-8"),
                          "qa_sequence_worker.py": (ROOT / "examples/qa_sequence_worker.py").read_text(encoding="utf-8")},
                "command": ["python3", "clip_worker.py"], "artifact": "bundle.json", "timeout_seconds": 120}
        task_path = args.output / f"{name}.json"
        task_path.write_text(json.dumps(task), encoding="utf-8")
        for target in ("windows-docker", "arch"):
            folder = args.output / f"{name}-{target}"
            folder.mkdir()
            command = ([sys.executable, "-B", str(ROOT / "scripts/openbuildnet.py"), "run", str(task_path)]
                       if target == "windows-docker" else
                       [sys.executable, "-B", str(ROOT / "scripts/openbuildnet_peer.py"), "submit", args.peer,
                        str(task_path), "--platform", "linux/amd64", "--output", str(folder)])
            started = time.perf_counter()
            reply = subprocess.run(command, capture_output=True, timeout=180)
            decoded = json.loads(reply.stdout)
            result = decoded if target == "windows-docker" else decoded["result"]
            # 本機 runner 仍保有自己的任務狀態；批次另存日誌與原始封裝，方便獨立查閱。
            if target == "windows-docker":
                for key, filename in (("log", "build.log"), ("artifact", "bundle.json")):
                    if result.get(key):
                        destination = folder / filename
                        shutil.copy2(result[key], destination)
                        result[key] = str(destination)
            (folder / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
            if not result["artifact"]:
                raise SystemExit(f"No report: {result}")
            bundle = json.loads(Path(result["artifact"]).read_text(encoding="utf-8"))
            clip, qa = bundle["clip"], bundle["sequence"]
            for filename, report in (("clip.json", clip), ("sequence.json", qa)):
                (folder / filename).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if reply.returncode != int(failure) or result["exit_code"] != int(failure):
                raise SystemExit(f"Unexpected exit: {result}, {clip}")
            if bool(clip["errors"]) != failure or clip["verdict"] != ("失敗" if failure else "通過"):
                raise SystemExit(f"Unexpected report: {clip}")
            if not failure:
                video = base64.b64decode(bundle["video_base64"], validate=True)
                if hashlib.sha256(video).hexdigest() != clip["output"]["sha256"] or clip["source_sha256"] != digest:
                    raise SystemExit("Video or source digest mismatch")
                (folder / "clip.mp4").write_bytes(video)
                if qa["errors"] or qa["frames"] != clip["probe"]["frames"]:
                    raise SystemExit(f"QA failure: {qa}")
                if name.startswith("render"):
                    probe = expected["expected"]["probe"]
                    for key in ("width", "height", "frames", "avg_frame_rate"):
                        if clip["probe"][key] != probe[key]:
                            raise SystemExit(f"Probe mismatch: {clip}")
                    if abs(clip["probe"]["duration"] - probe["duration"]) > expected["tolerance"]["duration_seconds"]:
                        raise SystemExit("Duration mismatch")
                    for key in ("mean_abs_diff", "max_abs_diff"):
                        if abs(qa[key] - expected["reference_metrics"][key]) > expected["tolerance"][key]:
                            raise SystemExit(f"QA fixture mismatch: {qa}")
            record = {"case": name, "target": target, "task_id": result["task_id"],
                      "exit_code": result["exit_code"], "end_to_end_seconds": round(time.perf_counter() - started, 3),
                      "worker_seconds": clip["elapsed_seconds"], "probe": clip["probe"],
                      "mean_abs_diff": qa["mean_abs_diff"] if qa else None}
            records.append(record)
            (args.output / "acceptance.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
            print(json.dumps(record), flush=True)


if __name__ == "__main__":
    main()
