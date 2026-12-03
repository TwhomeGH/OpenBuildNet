"""依 QA v0.2 契約逐幀檢查單一 WebP/GIF，失敗時仍保存 sequence.json。"""
import base64
import hashlib
import io
import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

MAX_PIXELS = 1_000_000
MAX_FRAMES = 300


def black_border(image):
    """回傳首幀四邊的連續黑邊像素數，沿用製作端灰階 <= 16 門檻。

    Args:
        image: 已解碼影像。
    Returns:
        top、bottom、left、right 的像素數；逐列完整檢查，避免漏掉亮點。
    """
    gray = image.convert("L")
    width, height = gray.size
    result = {}
    for side, limit in (("top", height), ("bottom", height),
                        ("left", width), ("right", width)):
        count = 0
        for offset in range(limit):
            if side == "top":
                box = (0, offset, width, offset + 1)
            elif side == "bottom":
                box = (0, height - offset - 1, width, height - offset)
            elif side == "left":
                box = (offset, 0, offset + 1, height)
            else:
                box = (width - offset - 1, 0, width - offset, height)
            if gray.crop(box).getextrema()[1] > 16:
                break
            count += 1
        result[side] = count
    return result


def check(data, source_hash, expect):
    """核對來源雜湊、序列規格與逐幀品質，回傳包含錯誤的報告。

    Args:
        data: 一個 WebP 或 GIF 的原始位元組。
        source_hash: 提交端的 SHA-256。
        expect: width、height、frames 正整數與 max_diff（0–255）。
    Returns:
        QA v0.2 報告，另附 sha256；幀索引從 0 起算。無法比較的幀對以 null 表示。
        空白幀及跳幀供診斷，黑邊超過 4 px 或結構錯誤會寫入 errors。
    """
    report = {"frames": 0, "spec": {"width": None, "height": None},
              "mean_abs_diff": None, "max_abs_diff": None, "per_frame_diff": [],
              "flagged_frames": [], "blank_frames": [], "black_border": {},
              "errors": [], "sha256": hashlib.sha256(data).hexdigest()}
    try:
        if report["sha256"] != source_hash:
            raise ValueError("source SHA-256 mismatch")
        if not isinstance(expect, dict) or not all(
            type(expect.get(key)) is int and expect[key] > 0
            for key in ("width", "height", "frames")
        ):
            raise ValueError("qa.expect requires positive integer width, height and frames")
        threshold = expect.get("max_diff")
        if (type(threshold) not in (int, float) or not math.isfinite(threshold)
                or not 0 <= threshold <= 255):
            raise ValueError("qa.expect.max_diff must be finite and between 0 and 255")
        if expect["width"] * expect["height"] > MAX_PIXELS or expect["frames"] > MAX_FRAMES:
            raise ValueError("expected sequence exceeds worker pixel/frame limit")
        previous = None
        with Image.open(io.BytesIO(data), formats=["WEBP", "GIF"]) as sequence:
            while True:
                index = report["frames"]
                try:
                    sequence.seek(index)
                except EOFError:
                    break
                if index >= MAX_FRAMES or sequence.width * sequence.height > MAX_PIXELS:
                    raise ValueError("decoded sequence exceeds worker pixel/frame limit")
                current = sequence.convert("RGB")
                current.load()
                report["frames"] += 1
                if index == 0:
                    report["spec"] = dict(width=current.width, height=current.height)
                    report["black_border"] = black_border(current)
                    if any(value > 4 for value in report["black_border"].values()):
                        report["errors"].append("black_border exceeds 4 pixels")
                if current.size != (expect["width"], expect["height"]):
                    report["errors"].append(f"frame {index}: size {current.size} != expected "
                                            f"{expect['width']}x{expect['height']}")
                if ImageStat.Stat(current.convert("L")).stddev[0] < 3:
                    report["blank_frames"].append(index)
                if previous is not None:
                    difference = None
                    if previous.size == current.size:
                        raw = sum(ImageStat.Stat(ImageChops.difference(previous, current)).mean) / 3
                        difference = round(raw, 2)
                        if raw > threshold:
                            report["flagged_frames"].append(
                                {"from": index - 1, "to": index, "diff": difference})
                    else:
                        report["errors"].append(f"frame {index}: mixed frame sizes")
                    report["per_frame_diff"].append(difference)
                previous = current
        if report["frames"] != expect["frames"]:
            report["errors"].append(f"frame count {report['frames']} != {expect['frames']}")
    except (OSError, ValueError, EOFError, Image.DecompressionBombError) as error:
        report["errors"].append(str(error))
    differences = report["per_frame_diff"]
    if differences and all(value is not None for value in differences):
        report["mean_abs_diff"] = round(sum(differences) / len(differences), 2)
        report["max_abs_diff"] = max(differences)
    return report


def main():
    """讀取唯一序列、來源雜湊與 qa.json，保存 UTF-8 報告並回傳 0 或 1。"""
    try:
        inputs = [path for path in (Path("sequence.webp.b64"), Path("sequence.gif.b64"))
                  if path.exists()]
        if len(inputs) != 1:
            raise ValueError("expected exactly one sequence.webp.b64 or sequence.gif.b64")
        data = base64.b64decode(inputs[0].read_bytes(), validate=True)
        qa = json.loads(Path("qa.json").read_text(encoding="utf-8"))
        report = check(data, Path("source.sha256").read_text(encoding="utf-8"), qa["qa"]["expect"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        report = check(b"", "", {})
        report["errors"] = [str(error)]
    Path("sequence.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
