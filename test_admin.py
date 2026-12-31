from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock, MagicMock
from types import SimpleNamespace as NS
from pathlib import Path
import sys
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

class AdminTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        scope=dict(__package__="fixture")
        self.save=AsyncMock()
        self.auth=MagicMock()
        stub=NS(scan=None,save_import=None,upgrade=None,resolve=None,config_upgrade=None,
                capacity=AsyncMock(return_value=100),set_capacity=self.save)
        app=web.Application()
        self.runtime=NS(state=AsyncMock(return_value=(False,0)),journal=AsyncMock(return_value=[]),change=AsyncMock())
        with patch.dict(sys.modules,{"fixture":NS(runtime=self.runtime),
            "fixture.checkout":NS(guard=lambda *args:MagicMock()),"fixture.allocation":stub,
            "fixture.settings":NS(LIMIT=100,ENABLED=False),
            "fixture.discovery":NS(Catalog=MagicMock(),forecast=None),
            "aiogram.filters":NS(Command=None),"bot.plugins.spec":NS(Plugin=object),
            "bot.app.web.admin_api_impl.auth":NS(_require_admin_user_id=self.auth)}):
            exec(Path("plugin.py").read_text(),scope)
            scope["Allocator"]().setup_web(NS(session_factory=MagicMock(),services={"panel_service":None}),app,scope="webapp")
        self.scope=scope
        self.routes={r.method:r.handler for r in app.router.routes()}

    async def test_no_access(self):
        self.auth.side_effect=web.HTTPForbidden
        for method in ("GET","POST"):
            with self.assertRaises(web.HTTPForbidden):
                await self.routes[method](make_mocked_request(method,"/"))
        self.save.assert_not_called()

    async def test_preview_mode(self):
        response=await self.routes["GET"](make_mocked_request("GET","/"))
        self.assertIn('"lab": false',response.text)
        self.save.assert_not_called()

    async def test_reject_form(self):
        with self.assertRaises(web.HTTPUnsupportedMediaType):
            await self.routes["POST"](make_mocked_request("POST","/"))

    async def test_thresholds(self):
        from collections import Counter
        self.scope["forecast"]=__import__("discovery").forecast
        pool=tuple("abcde")
        report=self.scope["summarize"](pool,pool[1:],{k:k for k in pool},
            Counter(a=1,b=99,c=95,d=80,e=79), Counter(b=1),100)
        self.assertEqual(report["next"],"c")
        self.assertEqual(report["free"],46)
        self.assertEqual([r["state"] for r in report["rows"]],
                         ["offline","full","critical","warning","ok"])

    async def test_report_read_only(self):
        import json
        self.scope["preview"]=AsyncMock(return_value=dict(rows=[],free=0,next=None))
        response=await self.routes["GET"](make_mocked_request("GET","/?preview=1"))
        self.assertEqual(json.loads(response.text)["free"],0)
        self.save.assert_not_called()

    async def test_confirmation(self):
        for body in [{"action":"enable"},{"action":"enable","confirm":"ALLOCATE"}]:
            req=make_mocked_request("POST","/",headers={"Content-Type":"application/json"})
            req.json=AsyncMock(return_value=body)
            with self.assertRaises(web.HTTPBadRequest):
                await self.routes["POST"](req)
        self.runtime.change.assert_not_awaited()

    async def test_stop(self):
        req=make_mocked_request("POST","/",headers={"Content-Type":"application/json"})
        req.json=AsyncMock(return_value={"action":"stop"})
        await self.routes["POST"](req)
        self.assertEqual(self.runtime.change.await_args.args[2:],(False,None))
        self.save.assert_not_called()
