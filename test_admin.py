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
        with patch.dict(sys.modules,{"fixture.allocation":stub,
            "fixture.settings":NS(LIMIT=100,ENABLED=False),
            "fixture.discovery":NS(Catalog=None,forecast=None),
            "aiogram.filters":NS(Command=None),"bot.plugins.spec":NS(Plugin=object),
            "bot.app.web.admin_api_impl.auth":NS(_require_admin_user_id=self.auth)}):
            exec(Path("plugin.py").read_text(),scope)
            scope["Allocator"]().setup_web(NS(session_factory=MagicMock()),app,scope="webapp")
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
