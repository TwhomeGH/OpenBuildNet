"""以可計算的無損序列驗證差值、邊界與錯誤報告。"""
import hashlib
import io
import unittest

from PIL import Image, ImageDraw

from examples.qa_sequence_worker import check


def sequence_bytes(kind="WEBP", border=0):
    """建立兩張差值固定為 10 的無損動畫，供本機與遠端驗收共用。"""
    images = []
    for shade in (50, 60):
        image = Image.new("RGB", (32, 24), (shade, shade, shade))
        ImageDraw.Draw(image).rectangle((8, 8, 23, 15), fill=(shade + 100,) * 3)
        if border:
            ImageDraw.Draw(image).rectangle((0, 0, 31, border - 1), fill="black")
        images.append(image)
    output = io.BytesIO()
    images[0].save(output, format=kind, save_all=True, append_images=images[1:],
                   duration=100, loop=0, lossless=True)
    return output.getvalue()


class SequenceTests(unittest.TestCase):
    def report(self, data, **changes):
        """依預設兩幀規格檢查資料，允許各測試覆寫預期值。"""
        expect = dict(width=32, height=24, frames=2, max_diff=40)
        return check(data, hashlib.sha256(data).hexdigest(), {**expect, **changes})

    def test_lossless_webp_and_gif_differences(self):
        """WebP 與 GIF 的相鄰 RGB 差固定為 10，索引及統計一致。"""
        for kind in ("WEBP", "GIF"):
            with self.subTest(kind=kind):
                report = self.report(sequence_bytes(kind), max_diff=9)
                self.assertEqual(report["errors"], [])
                self.assertEqual(report["frames"], 2)
                self.assertEqual(report["per_frame_diff"], [10.0])
                self.assertEqual(report["mean_abs_diff"], 10.0)
                self.assertEqual(report["flagged_frames"], [{"from": 0, "to": 1, "diff": 10.0}])
                self.assertEqual(report["blank_frames"], [])

    def test_border_threshold_and_structure_errors(self):
        """4 px 黑邊可接受，5 px 黑邊及錯誤尺寸／幀數皆失敗。"""
        self.assertEqual(self.report(sequence_bytes(border=4))["errors"], [])
        report = self.report(sequence_bytes(border=5))
        self.assertEqual(report["black_border"]["top"], 5)
        self.assertTrue(report["errors"])
        for changes in ({"width": 64}, {"frames": 3}, {"frames": 301}, {"max_diff": float("nan")}):
            self.assertTrue(self.report(sequence_bytes(), **changes)["errors"])

    def test_corruption_hash_and_blank_frame(self):
        """損壞檔案與錯誤雜湊回報失敗，單張純色影像列出空白幀。"""
        self.assertTrue(self.report(b"broken")["errors"])
        self.assertEqual(check(b"broken", "wrong", {})["errors"], ["source SHA-256 mismatch"])
        stream = io.BytesIO()
        Image.new("RGB", (32, 24), "white").save(stream, format="WEBP", lossless=True)
        report = self.report(stream.getvalue(), frames=1)
        self.assertEqual(report["blank_frames"], [0])
        self.assertEqual(report["per_frame_diff"], [])
        self.assertEqual(report["errors"], [])
