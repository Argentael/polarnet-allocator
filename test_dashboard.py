import sys
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

import telegram_ui as ui


def report(n=1):
    return dict(next="ACCESS-CUSTOMERS-01", free=90*n, rows=[
        dict(name=f"ACCESS-CUSTOMERS-{i+1:02d}", active=10, reserved=0,
             free=90, limit=100, state="ok") for i in range(n)])


class DashboardTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.monitor = NS(authorized=AsyncMock(return_value=True),subscribe=AsyncMock(),
                          subscribed=AsyncMock(return_value=False))
        self.preview = AsyncMock(return_value=report())
        self.msg = NS(chat=NS(type="private",id=42),from_user=NS(id=42),
                      text="/allocator",answer=AsyncMock(),edit_text=AsyncMock())
        router = MagicMock()
        with patch.object(ui,"__spec__",None), patch.object(ui,"__package__","fixture"), patch.dict(sys.modules,{"fixture.monitor":self.monitor}):
            ui.attach(router, NS(session_factory=MagicMock()), self.preview,
                      AsyncMock(return_value=100), 100, False)
        self.command = router.message.register.call_args.args[0]
        self.callback = router.callback_query.register.call_args.args[0]

    async def click(self, data, uid=42):
        await self.callback(NS(data=data,from_user=NS(id=uid),message=self.msg,answer=AsyncMock()))

    async def test_report(self):
        await self.command(self.msg)
        body=self.msg.answer.await_args.args[0]
        self.assertIn("10%",body)
        self.assertIn("Симуляция",body)
        self.assertIn("Свободно 90",body)
        self.monitor.subscribe.assert_not_awaited()

    async def test_override(self):
        self.msg.text="/allocator 5"
        self.preview.return_value=dict(next=None, free=0, rows=[
            dict(name="A",active=10,reserved=0,free=0,limit=5,state="full")])
        await self.command(self.msg)
        call=self.msg.answer.await_args
        self.assertIn("Нет доступных мест",call.args[0])
        self.assertIn("Превышение на 5",call.args[0])
        self.assertNotIn("200%",call.args[0])
        self.assertIn("Сохранённый лимит · 100",call.args[0])
        await self.click(call.kwargs["reply_markup"].inline_keyboard[0][0].callback_data)
        self.assertEqual(self.preview.await_args.args[1],5)
        await self.click("pna:show:0:0")
        self.assertEqual(self.preview.await_args.args[1],100)

    async def test_preferences_without_panel(self):
        self.msg.text="/allocator alerts on"
        await self.command(self.msg)
        self.monitor.subscribe.assert_awaited_once_with(self.monitor.subscribe.await_args.args[0],42,True)
        self.assertIn("включены",self.msg.answer.await_args.args[0])
        await self.click("pna:off:0:0")
        self.assertEqual(self.monitor.subscribe.await_args.args[1:],(42,False))
        self.preview.assert_not_awaited()

    async def test_access(self):
        await self.click("pna:enable:0:0",43)
        self.monitor.authorized.assert_not_awaited()
        self.monitor.authorized.return_value=False
        await self.click("pna:enable:0:0")
        await self.command(self.msg)
        self.monitor.subscribe.assert_not_awaited()
        self.preview.assert_not_awaited()

    async def test_pages(self):
        body,buttons=ui.dashboard(report(16),100,0,1,True,True)
        self.assertIn("Страница 2 из 3",body)
        self.assertIn("Свободно 1440",body)
        self.assertIn("ACCESS-CUSTOMERS-07",body)
        self.assertNotIn("ACCESS-CUSTOMERS-13",body)
        self.assertIn("запись включена",body)
        self.assertTrue(all(len(b.callback_data.encode())<=64 for row in buttons.inline_keyboard for b in row))

    async def test_plan(self):
        self.msg.text="/allocator plan 105 100"
        self.preview.return_value=report(2)
        await self.command(self.msg)
        body=self.msg.answer.await_args.args[0]
        self.assertIn("1–90",body)
        self.assertIn("91–105",body)
        self.assertIn("Без места · 0",body)
        self.monitor.subscribe.assert_not_awaited()

    async def test_unavailable_plan(self):
        data=report(2)
        data["rows"][0]["state"]="offline"
        data["rows"][1]["reserved"]=3
        self.assertIn("Без места · 13",ui.plan_text(data,100,100))
