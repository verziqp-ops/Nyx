import asyncio
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch, Mock
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nyx"))
import brains
import game_logic as games
from game_session import Grid, parse, decide
from idea_book import Book
from input_guard import Guard
import workspace_tools as tools


class InputTests(unittest.TestCase):
    def setUp(self):
        self.g = Guard()
        self.g.target = 42, (10, 11)

    def check(self):
        self.g.validate(51, (10, 11), 42)

    def test_other_window_input_is_not_takeover(self):
        for vk in (1, 2, 65):
            self.g.physical(31, vk, True)
            self.check()

    def test_same_window_conflict_then_resume(self):
        with patch("input_guard.time.monotonic", return_value=1):
            self.g.physical(42, 1, True)
            with self.assertRaises(BlockingIOError):
                self.check()
            self.g.physical(42, 1, False)
        with patch("input_guard.time.monotonic", return_value=2):
            self.check()

    def test_handle_reuse_and_sibling_windows(self):
        for root, identity in [(42, (10, 99)), (44, (10, 11))]:
            with self.assertRaises(PermissionError):
                self.g.validate(root, identity, root)

    def test_stop_allows_release_only(self):
        self.g.stop.set()
        with self.assertRaises(PermissionError):
            self.check()
        self.g.validate(51, (10, 11), 42, True)

    def test_preview_cannot_write(self):
        agent = types.SimpleNamespace(desk=types.SimpleNamespace(execute=False))
        self.assertFalse(asyncio.run(tools.dispatch(agent, {"op":"start"}))["ok"])

    def test_no_enter_or_clipboard_for_draft(self):
        field = Mock(CurrentName="Chat", CurrentIsOffscreen=False, CurrentIsPassword=False, CurrentControlType=50004)
        value = field.GetCurrentPattern.return_value.QueryInterface.return_value
        value.CurrentIsReadOnly, value.CurrentValue = False, ""
        value.SetValue.side_effect = lambda s: setattr(value, "CurrentValue", s)
        bg = Mock()
        bg.focused_in.return_value = field
        with patch.dict(sys.modules, {"bg_input":bg, "comtypes":Mock(), "comtypes.client":Mock()}), patch.object(tools.guard, "check"):
            a = {"field":"Chat", "text":"Один\nДва"}
            self.assertFalse(tools.editor(1, "draft", a)["sent"])
            with self.assertRaises(PermissionError):
                tools.editor(1, "draft", a)
            bg.press.assert_not_called()
            value.SetValue.assert_called_once_with(a["text"])

    def test_screenshot_png(self):
        with tempfile.TemporaryDirectory() as d, patch.object(tools, "home", return_value=Path(d)), patch.object(tools, "capture", return_value=Image.new("RGB", (17, 22))):
            name = tools.Workspace().execute(42, "capture", {"scope":"window"})["file"]
            with Image.open(Path(d) / name) as im:
                self.assertEqual((im.format, im.size), ("PNG", (17, 22)))


class NotesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.book = Book(self.folder)
        self.book.run("start", {"project":"Монети"})

    def test_revision_and_export(self):
        for text in ("Жовті монети", "жовті   монети", "Великий інвентар"):
            first = self.book.run("add", {"text":text})
        self.assertEqual(first["count"], 2)
        self.book.run("replace", dict(first, index=2, text="Компактний інвентар"))
        with self.assertRaises(ValueError):
            self.book.run("export", dict(first, text="old"))
        current = self.book.run("list", {})
        self.assertEqual(current["entries"], ["Жовті монети", "Компактний інвентар"])
        file = self.book.run("export", dict(current, text="# ТЗ\n" + "\n".join(current["entries"])))["file"]
        self.assertNotIn("Великий", (self.folder / file).read_text(encoding="utf8"))

    def test_remove_and_restart(self):
        a = self.book.run("add", {"text":"Ідея"})
        self.book.run("remove", dict(a, index=1))
        other = Book(self.folder)
        self.assertEqual(other.run("list", {"project":"Монети"})["entries"], [])
        with self.assertRaises(PermissionError):
            other.run("add", {"text":"unintended"})

    def test_project_isolation(self):
        self.book.run("add", {"text":"shop"})
        self.book.run("start", {"project":"B"})
        self.assertEqual(self.book.run("list", {})["entries"], [])
        self.book.run("stop", {})
        with self.assertRaises(PermissionError):
            self.book.run("add", {"text":"after stop"})

    def test_no_path_escape(self):
        with self.assertRaises(ValueError):
            self.book.run("start", {"project":"../outside"})
        with self.assertRaises(PermissionError):
            self.book.run("read", {"file":"../outside.md"})


class BoardTests(unittest.TestCase):
    def test_xo_win_and_draw(self):
        self.assertEqual(games.minimax(".........")[0], 0)
        self.assertEqual(decide("xo", parse("xo", ["XX.", "OO.", "..."])), [("click", (0, 2))])

    def test_2048_merge_once(self):
        grid = [[2,2,4,4]] + [[0]*4]*3
        moved, gain = games.slide(grid, "left")
        self.assertEqual((moved[0],gain), ((4,8,0,0),12))
        self.assertNotEqual(games.expectimax(grid), "up")

    def test_cycle(self):
        for h, w in ((4,4),(6,5),(5,4)):
            path = games.cycle(h,w)
            self.assertEqual(len(set(path)), h*w)
            for a,b in zip(path,path[1:]+path[:1]):
                self.assertEqual(sum(abs(x-y) for x,y in zip(a,b)),1)

    def test_snake_free_path(self):
        self.assertEqual(games.snake(["BH.", "BBF", "..."]), "right")

    def test_mine_rules(self):
        self.assertEqual(games.mines(["1?"]), ("flag",(0,1),1.))
        self.assertEqual(games.mines(["F1?"]), ("click",(0,2),0.))
        self.assertEqual(games.mines(["?1?"])[2], .5)
        with self.assertRaises(ValueError):
            games.mines(["2?"])

    def test_visual_cells_at_two_scales(self):
        for side in (20, 36):
            im = Image.new("RGB", (side*4,side*2))
            grid = ["?F01", "102?"]
            draw = ImageDraw.Draw(im)
            for r,row in enumerate(grid):
                for c,v in enumerate(row):
                    draw.rectangle((c*side,r*side,(c+1)*side-1,(r+1)*side-1),fill=("red","yellow","blue","green","white")["?F012".index(v)])
            reader = Grid(im, [0,0,1000,1000], parse("mines", grid))
            self.assertEqual(reader.read(im), list(map(list, grid)))
            with self.assertRaises(ValueError):
                reader.read(Image.new("RGB", im.size, "black"))

    def test_uci_protocol_and_move(self):
        with tempfile.TemporaryDirectory() as temp:
            stub = Path(temp)/"engine.py"
            stub.write_text('import sys\nfor line in sys.stdin:\n if line.startswith("uci"): print("uciok",flush=True)\n if line.startswith("go"): print("bestmove e2e4",flush=True)\n')
            import subprocess
            original = subprocess.Popen
            with patch.object(games.subprocess, "Popen", side_effect=lambda argv, **kw: original([sys.executable, str(stub)], **kw)):
                fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
                self.assertEqual(games.stockfish(fen, stub), "e2e4")
                with self.assertRaises(ValueError):
                    games.stockfish(fen+"\nquit", stub)


class LocalTests(unittest.TestCase):
    def test_no_implicit_inference(self):
        with patch.dict(os.environ, {"NYX_LOCAL":"0"}), patch("brains.subprocess.Popen") as proc:
            with self.assertRaises(PermissionError):
                brains.local_advice("goal", None, [], lambda:False)
            proc.assert_not_called()

    def test_escape_rejected(self):
        import model_policy
        for value in ("../foo", "C:/weights", "//host/file", "x:ads"):
            with self.assertRaises(PermissionError):
                model_policy.local_asset(Path("E:/Nyx/AI"), value)

    def test_model_worker_lifetime(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"NYX_LOCAL":"1"}), patch("model_policy.local_asset", side_effect=lambda _, name, **kw: Path(d)/name), patch("brains.subprocess.Popen") as proc:
            child = proc.return_value.__enter__.return_value
            child.communicate.return_value = (b"review", b"")
            child.returncode = 0
            self.assertEqual(brains.local_advice("goal", b"image", [], lambda:False), "review")
            self.assertEqual(list((Path(d)/"temp").iterdir()), [])
            self.assertEqual(proc.call_args.kwargs["env"]["HF_HUB_OFFLINE"], "1")


@unittest.skipUnless(sys.platform == "win32", "Requires Win32")
class NativeWindowTests(unittest.TestCase):
    def setUp(self):
        import win32gui as gui
        import win32con as con
        import bg_input
        self.gui = gui
        import win32api
        import uuid
        self.messages = []

        def receive(hwnd, msg, wp, lp):
            if msg in (con.WM_LBUTTONDOWN, con.WM_CHAR):
                self.messages.append((hwnd, msg, wp))
                return 0
            if msg in (0x0317, 0x0318):  # WM_PRINT / WM_PRINTCLIENT
                gui.FillRect(wp, (0, 0, 140, 100), gui.GetStockObject(con.WHITE_BRUSH))
                return 0
            return gui.DefWindowProc(hwnd, msg, wp, lp)

        wc = gui.WNDCLASS()
        wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpszClassName = "NyxFixture" + uuid.uuid4().hex
        wc.lpfnWndProc = receive
        wc.hbrBackground = gui.GetStockObject(con.WHITE_BRUSH)
        gui.RegisterClass(wc)
        self.addCleanup(gui.UnregisterClass, wc.lpszClassName, wc.hInstance)

        def window(x):
            h = gui.CreateWindowEx(con.WS_EX_NOACTIVATE, wc.lpszClassName, "Nyx input test",
                                   con.WS_POPUP | con.WS_VISIBLE, x, 30, 140, 100, 0, 0, wc.hInstance, None)
            gui.UpdateWindow(h)
            self.addCleanup(gui.DestroyWindow, h)
            return h
        self.target, self.other = window(15), window(25)
        self.private = Guard()
        self.private.pin(self.target)
        self.enterContext(patch.dict(os.environ, {"NYX_INPUT_MODE":"independent", "SLIP_BACKGROUND":"1"}))
        self.enterContext(patch.object(bg_input, "guard", self.private))
        self.enterContext(patch.object(bg_input, "FENCE", None))
        self.bg = bg_input

    def test_post_to_covered_window_only(self):
        import win32con as con
        messages = self.messages
        before = self.gui.GetForegroundWindow()
        self.bg.click(self.target, (50, 55))
        self.bg.type_text(self.target, "ї")
        self.gui.PumpWaitingMessages()
        self.assertIn((self.target, con.WM_CHAR, ord("ї")), messages)
        self.assertTrue(any(msg == con.WM_LBUTTONDOWN for _,msg,_ in messages))
        self.assertTrue(all(h == self.target for h,_,_ in messages))
        self.assertEqual(before, self.gui.GetForegroundWindow())

    def test_refuse_wrong_window_and_implicit_enter(self):
        with self.assertRaises(PermissionError):
            self.bg.click(self.other, (50, 55))
        with self.assertRaises(PermissionError):
            self.bg.type_text(self.target, "message\n")
        self.private.stop.set()
        with self.assertRaises(PermissionError):
            self.bg.press(self.target, [37])

    def test_window_pinned_before_sandbox(self):
        import v2_stream
        args = types.SimpleNamespace(voice=False, display=None, execute=True, hwnd=str(self.target),
                                     sandbox="fixture")
        with patch.object(v2_stream, "guard", self.private), patch.object(v2_stream, "list_monitors",
                return_value=[{"primary":True, "rect":(0,0,600,400)}]), patch.object(
                    v2_stream, "sandbox_guard", return_value=lambda: "fixture stop"), patch.dict(
                    sys.modules, {"slip":types.SimpleNamespace(gemini_key=Mock())}):
            self.private.target = None
            self.assertEqual(asyncio.run(v2_stream._run_cli(args)), 3)
            self.assertEqual(self.private.target[0], self.target)

    def test_real_window_capture(self):
        with patch.object(tools, "guard", self.private):
            image = tools.capture(self.target, "window")
        self.assertEqual(image.size, (140, 100))
        self.assertEqual(image.getpixel((10,10)), (255,255,255))


class BoardWorkerTests(unittest.TestCase):
    def test_verified_xo_win_and_no_second_click(self):
        from game_session import Worker
        def draw(rows):
            im = Image.new("RGB", (120, 120))
            paint = ImageDraw.Draw(im)
            for y,row in enumerate(rows):
                for x,v in enumerate(row):
                    paint.rectangle((40*x,40*y,40*x+39,40*y+39), fill={"X":"white","O":"red",".":"black"}[v])
            return im
        rows = ["XX.", "OO.", "..."]
        worker = Worker(1, {"box":[0,0,1000,1000], "grid":rows, "game":"xo"})
        gui, bg = Mock(), Mock()
        gui.GetWindowRect.return_value = (20, 20, 140, 140)
        first, last = draw(rows), draw(["XXX","OO.","..."])
        with patch.dict(sys.modules, {"win32gui":gui, "bg_input":bg}), patch("game_session.guard", Guard()), \
                patch.dict(os.environ, {"NYX_INPUT_MODE":"original"}), \
                patch("game_session.capture", side_effect=[first, first, last, last]):
            worker.run()
        self.assertEqual(worker.moves, 1, worker.status)
        self.assertEqual(worker.status, "finished")
        bg.click.assert_called_once_with(1, (120,40), button="left")
