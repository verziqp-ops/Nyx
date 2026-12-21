import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"nyx"))
import intelligence as m


class ContextTests(unittest.TestCase):
    def test_project_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder:
            run=lambda op,**args:m.store(op,args,Path(folder))
            run("remember",project="Game",key="UI",text="жовті монети")
            self.assertFalse(run("recall",project="Other")["items"])
            self.assertEqual(run("recall",project="Game")["items"][0]["text"],"жовті монети")
            self.assertEqual(run("forget",project="Game",key="UI")["removed"],1)
            self.assertFalse(run("recall",project="Game")["items"])

    def test_sensitive(self):
        with self.assertRaises(ValueError):
            m.clean("password=secret")

    def test_relative(self):
        rect=(-500,0,500,500)
        self.assertEqual(m.position(rect,(0,250),"left",50),[450,500])
        with self.assertRaises(ValueError):
            m.position(rect,(490,250),"right",50)

    def test_recovery(self):
        a=SimpleNamespace()
        m.outcome(a,{"ok":False},"click[secret]")
        m.outcome(a,{"ok":True},"type secret")
        self.assertFalse(hasattr(a,"_lesson"))
        m.outcome(a,{"ok":True,"steps":["key:advanced"]},"key")
        self.assertEqual(a._lesson,["click","key"])

    def test_demo_scope(self):
        async def check():
            demo=m.Demo()
            demo.start(1)
            for h,msg in [(2,513),(1,256),(1,513)]:
                demo.observe(h,msg,(50,25),(0,0,100,100))
            self.assertEqual(demo.end(),[{"button":"left","xy":[500,250]}])
            self.assertFalse(demo.events)
        asyncio.run(check())

    def test_research(self):
        data={"results":[{"url":"https://learn.microsoft.com/test","title":"Doc"},
                         {"url":"https://other.example/"}]}
        requests=Mock()
        response=Mock(status_code=200)
        response.iter_content.return_value=[json.dumps(data).encode()]
        requests.get.return_value.__enter__=Mock(return_value=response)
        requests.get.return_value.__exit__=Mock(return_value=False)
        with patch.dict(sys.modules,{"requests":requests}),patch.object(m,"guard",Mock()):
            m.guard.stop.is_set.return_value=False
            self.assertEqual(len(m.research("Windows")["untrusted_results"]),1)

    def test_permission_denied(self):
        agent=SimpleNamespace(desk=SimpleNamespace(execute=True),sandbox_root=None,_confirm=AsyncMock(return_value=False))
        with patch.object(m,"store") as write:
            self.assertFalse(asyncio.run(m.dispatch(agent,{"op":"remember"}))["ok"])
            write.assert_not_called()
