"""驗證 S01 PNG fixture，先保存報告，尺寸不符時以退出碼 1 結束。"""
import base64
import hashlib
import io
import json
from pathlib import Path

from PIL import Image


def check(frame, source_hash, expected=(640, 360)):
    """核對 PNG 位元組與來源 SHA-256，回傳尺寸判定。

    Args:
        frame: PNG 的原始位元組。
        source_hash: 提交端計算的 SHA-256 十六進位字串。
        expected: 預期寬高；省略時沿用 640×360。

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
    return {"sha256": digest, "expected": list(expected), "actual": actual,
            "verdict": "通過" if actual == list(expected) else "素材尺寸不符"}


if __name__ == "__main__":
    frame = base64.b64decode(Path("frame.b64").read_bytes(), validate=True)
    spec = Path("qa.json")
    qa = json.loads(spec.read_text(encoding="utf-8"))["qa"] if spec.exists() else {}
    if not isinstance(qa, dict):
        raise ValueError("qa must be an object")
    expect = qa.get("expect", {"width": 640, "height": 360})
    if not isinstance(expect, dict) or not all(
        type(expect.get(key)) is int and expect[key] > 0 for key in ("width", "height")
    ):
        raise ValueError("qa.expect requires positive integer width and height")
    report = check(frame, Path("source.sha256").read_text(), (expect["width"], expect["height"]))
    Path("frame.json").write_text(json.dumps(report), encoding="utf-8")
    raise SystemExit(0 if report["verdict"] == "通過" else 1)
