import sys
from pathlib import Path
import io
import tempfile
import unittest
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nyx"))
import desktop_primitives as p
import desktop_files as d
from PIL import Image


class DesktopPrimitivesTests(unittest.TestCase):
    def test_region_frame_coordinates(self):
        stream = io.BytesIO()
        Image.new("RGB", (200, 100), "red").save(stream, format="PNG")
        result = p.crop_frame(stream.getvalue(), [100, 200, 600, 800])
        self.assertEqual(result.size, (100, 60))
        self.assertEqual(result.getpixel((0, 0)), (255, 0, 0))

    def test_invalid_region(self):
        for rect in ([0, 0, 1001, 20], [10, 5, 2, 30], None, [0, 0, 1.2, 20]):
            with self.subTest(rect=rect), self.assertRaises(ValueError):
                p.crop_frame(b"", rect)

    def test_search_query_is_data(self):
        q = "Тернопіль & test? #фото"
        u = urlsplit(p.search_url(q))
        self.assertEqual(u.netloc, "www.google.com")
        self.assertEqual(parse_qs(u.query), {"q": [q]})

    def test_copy_keeps_source_and_refuses_collision(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "dest").mkdir()
            (base / "a.txt").write_text("original")
            args = {"op": "copy", "names": ["a.txt"], "to": "dest"}
            self.assertTrue(d.run(base, args)["verified"])
            self.assertEqual((base / "a.txt").read_text(), "original")
            self.assertEqual((base / "dest" / "a.txt").read_text(), "original")
            self.assertFalse(d.run(base, args)["ok"])
