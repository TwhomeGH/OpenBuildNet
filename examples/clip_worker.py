"""以 RGB 串流執行小型 clip.render25d／clip.encode，封裝成片與驗收報告。

不將整段 PNG 寫入工作區。輸出 bundle.json 是現有單產物 runner 的傳輸封裝，
內含契約 clip.json、sequence.json 與 MP4 base64；不改變契約報告欄位。
"""
import base64
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
import time

from PIL import Image, ImageChops, ImageStat
if __package__:
    from .qa_sequence_worker import black_border
else:
    from qa_sequence_worker import black_border


def validate(spec):
    """驗證小型媒體任務參數並回傳參數及幀數。

    Args:
        spec: 含 type、clip 的任務規格。
    Returns:
        (clip 參數, 預期幀數)。
    Raises:
        ValueError: 規格無效或超出本 worker 已限定的容量範圍。
    """
    if spec.get("type") not in ("clip.render25d", "clip.encode"):
        raise ValueError("unsupported clip type")
    clip = spec["clip"]
    for key in ("width", "height"):
        if type(clip.get(key)) is not int or clip[key] <= 0 or clip[key] % 2:
            raise ValueError("width and height must be positive even integers")
    if clip["width"] * clip["height"] > 640 * 360:
        raise ValueError("worker currently supports at most 640x360 pixels")
    fps = clip.get("fps")
    if type(fps) not in (float, int) or not math.isfinite(fps) or not 1 <= fps <= 30:
        raise ValueError("fps must be finite and within 1..30")
    if type(clip.get("crf", 18)) is not int or not 0 <= clip.get("crf", 18) <= 51:
        raise ValueError("crf must be an integer within 0..51")
    if clip.get("pix_fmt", "yuv420p") != "yuv420p":
        raise ValueError("only yuv420p is supported")
    if spec["type"] == "clip.render25d":
        duration = clip.get("duration")
        if type(duration) not in (float, int) or not math.isfinite(duration) or duration <= 0:
            raise ValueError("duration must be finite and positive")
        frames = round(duration * fps)
        for key in ("zoomFrom", "zoomTo"):
            value = clip.get(key, 1.0 if key == "zoomFrom" else 1.08)
            if type(value) not in (float, int) or not math.isfinite(value) or not 1 <= value <= 4:
                raise ValueError("zoom must be finite and within 1..4")
        pan = clip.get("pan", [0.5] * 4)
        if not isinstance(pan, list) or len(pan) != 4 or any(
            type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 1
            for value in pan
        ):
            raise ValueError("pan requires four coordinates within 0..1")
        if type(clip.get("ease", False)) is not bool:
            raise ValueError("ease must be boolean")
    else:
        frames = spec.get("frames")
    if type(frames) is not int or not 2 <= frames <= 120:
        raise ValueError("worker requires 2..120 frames")
    return clip, frames


def render_frames(data, clip, count):
    """依製作端浮點取景與 bicubic 算法，依序產生 RGB 影格。

    Args:
        data: PNG 原始位元組。
        clip: 已驗證的運鏡參數。
        count: 影格數。
    Yields:
        一張 RGB Pillow Image。
    """
    width, height = clip["width"], clip["height"]
    with Image.open(io.BytesIO(data), formats=["PNG"]) as source:
        if source.width * source.height > 1_000_000:
            raise ValueError("source exceeds pixel limit")
        work = source.convert("RGB").resize((width * 2, height * 2), Image.Resampling.LANCZOS)
    pan = clip.get("pan", [0.5] * 4)
    start, end = clip.get("zoomFrom", 1.0), clip.get("zoomTo", 1.08)
    for index in range(count):
        fraction = index / (count - 1)
        if clip.get("ease", False):
            fraction = fraction * fraction * (3 - 2 * fraction)
        zoom = start + (end - start) * fraction
        window_width, window_height = work.width / zoom, work.height / zoom
        cx = pan[0] + (pan[2] - pan[0]) * fraction
        cy = pan[1] + (pan[3] - pan[1]) * fraction
        x = min(max(cx * work.width - window_width / 2, 0), work.width - window_width)
        y = min(max(cy * work.height - window_height / 2, 0), work.height - window_height)
        yield work.transform((width, height), Image.Transform.AFFINE,
                             (window_width / width, 0, x, 0, window_height / height, y),
                             resample=Image.Resampling.BICUBIC)


def sequence_frames(data, clip, count):
    """將單一 WebP 解碼成 RGB 影格；尺寸與幀數不符時拋出 ValueError。"""
    with Image.open(io.BytesIO(data), formats=["WEBP"]) as sequence:
        if sequence.n_frames != count:
            raise ValueError("input frame count mismatch")
        for index in range(count):
            sequence.seek(index)
            if sequence.size != (clip["width"], clip["height"]):
                raise ValueError("input frame size mismatch")
            yield sequence.convert("RGB")


def decoded_qa(path, clip, count):
    """串流解碼 MP4 並回傳逐幀 QA；不保存中間 PNG。

    Args:
        path: 成片路徑。
        clip: 已核對 ffprobe 尺寸的參數。
        count: 預期幀數。
    Returns:
        sequence.json 的統計與錯誤。
    Raises:
        ValueError: 解碼器失敗或影格不完整。
    """
    report = dict(frames=0, spec={key: clip[key] for key in ("width", "height")},
                  mean_abs_diff=None, max_abs_diff=None, per_frame_diff=[],
                  flagged_frames=[], blank_frames=[], black_border={}, errors=[])
    size = clip["width"] * clip["height"] * 3
    with subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "1", "-i", str(path),
                           "-threads", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                          stdout=subprocess.PIPE) as process:
        try:
            previous = None
            while True:
                raw = process.stdout.read(size)
                if not raw:
                    break
                if len(raw) != size or report["frames"] >= count:
                    raise ValueError("unexpected decoded frame data")
                frame = Image.frombytes("RGB", (clip["width"], clip["height"]), raw)
                index = report["frames"]
                if index == 0:
                    report["black_border"] = black_border(frame)
                if ImageStat.Stat(frame.convert("L")).stddev[0] < 3:
                    report["blank_frames"].append(index)
                if previous is not None:
                    difference = sum(ImageStat.Stat(ImageChops.difference(previous, frame)).mean) / 3
                    report["per_frame_diff"].append(round(difference, 2))
                    if difference > 40:
                        report["flagged_frames"].append({"from": index - 1, "to": index, "diff": round(difference, 2)})
                previous = frame
                report["frames"] += 1
            if process.wait(timeout=10):
                raise ValueError("ffmpeg decoding failed")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    if report["frames"] != count:
        report["errors"].append("decoded frame count mismatch")
    if any(value > 4 for value in report["black_border"].values()):
        report["errors"].append("black_border exceeds 4 pixels")
    diffs = report["per_frame_diff"]
    if diffs:
        report.update(mean_abs_diff=round(sum(diffs) / len(diffs), 2), max_abs_diff=max(diffs))
    return report


def main():
    """執行受 runner 時限保護的任務，正常結束或可捕捉錯誤時保存 bundle.json。

    runner 強制停止或 OOM 時不保證能保存報告；不回傳未完成的 MP4。
    """
    started = time.perf_counter()
    report = dict(type=None, input={}, output={}, probe={}, verdict="失敗", errors=[])
    bundle = {"clip": report, "sequence": None, "video_base64": None}
    try:
        spec = json.loads(Path("clip-spec.json").read_text(encoding="utf-8"))
        report["type"] = spec["type"]
        clip, count = validate(spec)
        data = base64.b64decode(Path("media.b64").read_bytes(), validate=True)
        digest = hashlib.sha256(data).hexdigest()
        if digest != Path("source.sha256").read_text():
            raise ValueError("source SHA-256 mismatch")
        report["source_sha256"] = digest
        report["input"] = dict(frames=count, fps=clip["fps"])
        if spec["type"] == "clip.render25d":
            report["input"].update(image="media.b64", duration=clip["duration"],
                                   zoom_from=clip.get("zoomFrom", 1.0), zoom_to=clip.get("zoomTo", 1.08),
                                   pan=clip.get("pan", [0.5] * 4), ease=clip.get("ease", False))
        frames = (render_frames if spec["type"] == "clip.render25d" else sequence_frames)(data, clip, count)
        path = Path("clip.mp4")
        command = ["ffmpeg", "-n", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                   "-s", f"{clip['width']}x{clip['height']}", "-r", str(clip["fps"]), "-i", "pipe:0",
                   "-an", "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p",
                   "-crf", str(clip.get("crf", 18)), "-movflags", "+faststart", str(path)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
            try:
                for frame in frames:
                    process.stdin.write(frame.tobytes())
                process.stdin.close()
                if process.wait(timeout=30):
                    raise ValueError("ffmpeg encoding failed")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        if path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("video exceeds bundled artifact limit")
        video = path.read_bytes()
        report["output"] = dict(file="clip.mp4", bytes=len(video), sha256=hashlib.sha256(video).hexdigest())
        bundle["video_base64"] = base64.b64encode(video).decode("ascii")
        result = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
                                 "-show_entries", "stream=nb_read_frames,width,height,avg_frame_rate",
                                 "-show_entries", "format=duration", "-of", "json", str(path)],
                                capture_output=True, check=True, timeout=30)
        probe = json.loads(result.stdout)
        stream = probe["streams"][0]
        report["probe"] = dict(width=stream["width"], height=stream["height"],
                               frames=int(stream["nb_read_frames"]), avg_frame_rate=stream["avg_frame_rate"],
                               duration=float(probe["format"]["duration"]))
        for key, expected in (("width", clip["width"]), ("height", clip["height"]), ("frames", count)):
            if report["probe"][key] != expected:
                raise ValueError(f"probe {key} mismatch")
        if abs(report["probe"]["duration"] - count / clip["fps"]) > 0.15:
            raise ValueError("probe duration mismatch")
        bundle["sequence"] = decoded_qa(path, clip, count)
        report["errors"].extend(bundle["sequence"]["errors"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        report["errors"].append(str(error))
    report["verdict"] = "失敗" if report["errors"] else "通過"
    report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    Path("bundle.json").write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
