"""驗證串流媒體 worker 在編碼前拒絕無效參數，並維持原取景算法。"""
import io
import unittest

from PIL import Image
from examples.clip_worker import render_frames, validate


class ClipTests(unittest.TestCase):
    def test_invalid_parameters_before_execution(self):
        """奇數尺寸、非有限數字、錯誤取景與過大工作量皆不可送入編碼器。"""
        baseline = dict(width=640, height=360, fps=24, duration=4)
        for change in ({"width": 639}, {"width": 1920}, {"fps": float("nan")},
                       {"duration": 0}, {"duration": 60}, {"zoomFrom": 0.5},
                       {"pan": [0, 0, 1]}, {"ease": "false"}, {"crf": 60}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate({"type": "clip.render25d", "clip": {**baseline, **change}})

    def test_stationary_frame_matches_full_image_sampling(self):
        """不運鏡時，每張影格相同且符合製作端的全圖取樣。"""
        source = Image.new("RGB", (16, 16))
        source.putdata([(x * 16, y * 16, 80) for y in range(16) for x in range(16)])
        buffer = io.BytesIO()
        source.save(buffer, format="PNG")
        clip = dict(width=16, height=16, fps=2, duration=1, zoomFrom=1, zoomTo=1)
        _, count = validate({"type": "clip.render25d", "clip": clip})
        frames = list(render_frames(buffer.getvalue(), clip, count))
        expected = source.resize((32, 32), Image.Resampling.LANCZOS).transform(
            (16, 16), Image.Transform.AFFINE, (2, 0, 0, 0, 2, 0), resample=Image.Resampling.BICUBIC)
        self.assertEqual(len(frames), 2)
        for frame in frames:
            self.assertEqual(frame.tobytes(), expected.tobytes())
