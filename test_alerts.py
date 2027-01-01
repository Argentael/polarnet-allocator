import sys
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock, MagicMock
from types import SimpleNamespace as NS
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from monitor import changes, authorized


def report(state,free):
    return dict(rows=[dict(name="ACCESS-CUSTOMERS-01",state=state,
                           active=100-free,reserved=0,limit=100)],free=free)


class AlertTests(IsolatedAsyncioTestCase):
    def test_transitions(self):
        old = {}
        for state,free,count in [("ok",21,0),("warning",20,1),("warning",10,0),
                ("critical",5,1),("full",0,2),("full",0,0),("ok",21,2),("warning",20,1)]:
            old, lines = changes(old,report(state,free))
            self.assertEqual(len(lines),count)

    async def test_recipient(self):
        account=NS(user_id=99,is_banned=False)
        lookup=AsyncMock(return_value=account)
        role=AsyncMock(return_value=True)
        with patch.dict(sys.modules,{"bot.services.account_roles":NS(is_admin=role),
                "db.dal.user_reads_dal":NS(get_user_by_telegram_id=lookup)}):
            self.assertTrue(await authorized(None,42))
            role.assert_awaited_once_with(None,99)
            role.return_value=False
            self.assertFalse(await authorized(None,42))
            role.return_value=True
            account.is_banned=True
            self.assertFalse(await authorized(None,42))
            lookup.return_value=None
            self.assertFalse(await authorized(None,42))

    async def asyncSetUp(self):
        self.check=AsyncMock(return_value=False)
        self.created=0
        self.enabled=AsyncMock(return_value=True)
        self.release=AsyncMock()
        self.status=200
        async def handler(request):
            self.created+=1
            return web.json_response(await request.json(),status=self.status)
        scope=dict(__package__="fixture")
        stub=NS(_require_user_id=lambda request:10, _sale_mode_base=lambda mode:mode,
                _json_error=lambda status,code,msg:web.json_response(dict(error=code),status=status))
        ctx=NS(session_factory=MagicMock(),settings=NS(tariffs_config=NS(require=lambda key:NS(squad_uuids=["a"]))))
        with patch.dict(sys.modules,{"fixture.runtime":NS(reserve=self.check,enabled=self.enabled,release=self.release),
                     "bot.app.web.webapp.billing_payments":stub}):
            exec(Path("checkout.py").read_text(),scope)
            app=web.Application(middlewares=[scope["guard"](ctx,None,100)])
        app.router.add_post("/api/payments",handler)
        self.client=TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_full(self):
        result=await self.client.post("/api/payments",json={"tariff_key":"prime"})
        self.assertEqual(result.status,409)
        self.assertEqual(self.created,0)

    async def test_string_false_is_not_a_gift(self):
        for value in ("false", "0", "off"):
            result = await self.client.post("/api/payments", json={"tariff_key":"prime","gift":value})
            self.assertEqual(result.status, 409)
        self.assertEqual(self.created, 0)

    async def test_unavailable(self):
        self.check.side_effect=TimeoutError()
        result=await self.client.post("/api/payments",json={"tariff_key":"prime"})
        self.assertEqual(result.status,503)
        self.assertEqual(self.created,0)

    async def test_renew(self):
        self.check.return_value=True
        payload={"tariff_key":"prime","sale_mode":"subscription"}
        result=await self.client.post("/api/payments",json=payload)
        self.assertEqual(await result.json(),payload)
        self.assertEqual(self.created,1)

    async def test_unrelated(self):
        for extra in ({"gift":True},{"sale_mode":"topup"},{"method":"subscription_days"}):
            result=await self.client.post("/api/payments",json=dict(tariff_key="prime",**extra))
            self.assertEqual(result.status,200)
        self.check.assert_not_called()

    async def test_simulation(self):
        self.enabled.return_value=False
        response=await self.client.post("/api/payments",json={"tariff_key":"prime"})
        self.assertEqual(response.status,200)
        self.check.assert_not_called()

    async def test_reject_releases_ticket(self):
        self.status=400
        self.check.return_value="reservation"
        response=await self.client.post("/api/payments",json={"tariff_key":"prime"})
        self.assertEqual(response.status,400)
        self.assertEqual(self.release.await_args.args[1:],(10,"reservation"))
