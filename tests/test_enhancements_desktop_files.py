import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nyx"))
import desktop_files as d


class DesktopFilesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def run_op(self, op, **args):
        return d.run(self.base, {"op": op, **args})

    def test_folder_and_move(self):
        (self.base / "Фото.png").write_bytes(b"photo")
        self.assertTrue(self.run_op("mkdir", names=["Фото"])["verified"])
        result = self.run_op("move", names=["Фото.png"], to="Фото")
        self.assertTrue(result["verified"])
        self.assertFalse((self.base / "Фото.png").exists())
        self.assertEqual((self.base / "Фото" / "Фото.png").read_bytes(), b"photo")

    def test_folder_move_and_rename(self):
        (self.base / "Old").mkdir()
        (self.base / "Archive").mkdir()
        self.assertTrue(self.run_op("rename", name="Old", new_name="New")["ok"])
        self.assertTrue(self.run_op("move", names=["New"], to="Archive")["ok"])
        self.assertTrue((self.base / "Archive" / "New").is_dir())

    def test_collision_no_overwrite(self):
        (self.base / "Dest").mkdir()
        (self.base / "a.txt").write_text("source")
        (self.base / "Dest" / "a.txt").write_text("existing")
        self.assertFalse(self.run_op("move", names=["a.txt"], to="Dest")["ok"])
        self.assertEqual((self.base / "a.txt").read_text(), "source")
        self.assertEqual((self.base / "Dest" / "a.txt").read_text(), "existing")

    def test_path_escape_and_reserved_names(self):
        for name in ("../outside", r"C:\Windows", "desktop.ini", "CON", "x/y", "a."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.run_op("mkdir", names=[name])

    def test_stop_prevents_mutation(self):
        with self.assertRaises(PermissionError):
            d.run(self.base, {"op":"mkdir", "names":["Never"]}, lambda: True)
        self.assertFalse((self.base / "Never").exists())

    def test_partial_failure_reported(self):
        (self.base / "Dest").mkdir()
        (self.base / "a").write_text("x")
        result = self.run_op("move", names=["a", "missing"], to="Dest")
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "partly")
        self.assertEqual(len(result["did"]), 1)
        self.assertEqual(len(result["problems"]), 1)

    def test_link_refused_when_supported(self):
        (self.base / "Dest").mkdir()
        try:
            (self.base / "link").symlink_to(self.base / "Dest", target_is_directory=True)
        except OSError:
            self.skipTest("Symlink creation unavailable")
        result = self.run_op("move", names=["link"], to="Dest")
        self.assertFalse(result["ok"])
        self.assertTrue((self.base / "link").is_symlink())
