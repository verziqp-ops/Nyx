import asyncio
import sys
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"nyx"))
from input_guard import Guard, desktop_scope, locked


class Desktop(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, NYX_INPUT_MODE="independent", NYX_SCOPE="desktop", NYX_TARGET_PID=""))

    def test_independent_is_not_locked(self):
        self.assertTrue(desktop_scope())
        self.assertFalse(locked())
        with patch.dict(os.environ, NYX_SCOPE="locked", NYX_TARGET_PID="123"):
            self.assertTrue(locked())
            self.assertFalse(desktop_scope())

    def test_new_target_rejects_old_input(self):
        guard = Guard()
        with patch.dict(sys.modules, {"win32process": SimpleNamespace(GetWindowThreadProcessId=lambda h:(3,h))}):
            guard.pin(10)
            guard.physical(10,1,True)
            guard.pin(20)
            guard.validate(20,(3,20),20)
            with self.assertRaises(PermissionError):
                guard.validate(10,(3,10),10)

    @unittest.skipUnless(sys.platform=="win32","Windows Live")
    def test_switch_and_lock(self):
        import v2_stream as live
        a=live.StreamAgent.__new__(live.StreamAgent)
        a.root=10
        a.desk=SimpleNamespace(rect=(0,0,800,600),execute=True,background=True)
        a._settle=AsyncMock()
        a.send_frame=AsyncMock()
        a._viewport_text=lambda:["app"]
        a._focus_name=lambda:"app"
        a.done_steps=[]
        a._remember_root=Mock()
        a._overridden=lambda:False
        a.allow_launch=True
        a.app_only=False
        a.sandbox_root=None
        gui=Mock()
        gui.GetWindowRect.return_value=(10,10,400,400)
        gui.GetWindowText.return_value="Test"
        gui.GetAncestor.return_value=22
        gui.GetClassName.return_value="Test"
        with patch.dict(sys.modules,{"win32gui":gui}),patch.object(live,"guard",Guard()) as g,patch("win32process.GetWindowThreadProcessId",return_value=(3,4)):
            self.assertTrue(asyncio.run(a.target_window({"x":100,"y":200}))["ok"])
            self.assertEqual((a.root,a.desk.fence_root,g.target[0]),(22,22,22))
            a.send_frame.assert_awaited_once()
            with patch.dict(os.environ,NYX_SCOPE="locked"):
                self.assertFalse(asyncio.run(a.open_app("Chrome"))["ok"])
                self.assertFalse(asyncio.run(a.target_window({"x":200,"y":200}))["ok"])
