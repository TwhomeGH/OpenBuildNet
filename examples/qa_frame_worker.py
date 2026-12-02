"""驗證既有 S01 PNG fixture；尺寸不符仍以成功任務回傳判定報告。"""
import base64
import hashlib
import io
import json
from pathlib import Path

from PIL import Image


def check(frame, source_hash):
    """核對 PNG 位元組與來源 SHA-256，回傳尺寸判定。

    Args:
        frame: PNG 的原始位元組。
        source_hash: 提交端計算的 SHA-256 十六進位字串。

    Returns:
        包含雜湊、預期與實際尺寸及素材判定的字典。

    Raises:
        ValueError: 雜湊不符或圖片超過樣本像素上限。
        OSError: Pillow 無法驗證或解碼圖片。
    """
    digest = hashlib.sha256(frame).hexdigest()
    if digest != source_hash:
        raise ValueError("source SHA-256 mismatch")
    with Image.open(io.BytesIO(frame), formats=["PNG"]) as image:
        if image.width * image.height > 4_000_000:
            raise ValueError("frame exceeds sample pixel limit")
        image.verify()
    with Image.open(io.BytesIO(frame), formats=["PNG"]) as image:
        image.load()
        actual = list(image.size)
    return {"sha256": digest, "expected": [640, 360], "actual": actual,
            "verdict": "通過" if actual == [640, 360] else "素材尺寸不符"}


if __name__ == "__main__":
    frame = base64.b64decode(Path("frame.b64").read_bytes(), validate=True)
    report = check(frame, Path("source.sha256").read_text())
    Path("frame.json").write_text(json.dumps(report), encoding="utf-8")
