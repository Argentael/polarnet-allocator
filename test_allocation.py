"""Contract tests with fake MiniShop dependencies. No database connection."""
import sys
import types
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock, MagicMock
from types import SimpleNamespace as NS
from pathlib import Path
import policy

class Tests(IsolatedAsyncioTestCase):
    def setUp(self):
        scope=dict(__package__="fixture")
        with patch.dict(sys.modules,{"sqlalchemy":NS(text=str),
                "bot.infra.panel_squads":NS(PanelSquadResolution=NS),
                "fixture.policy":policy}):
            exec(Path("allocation.py").read_text(),scope)
        self.resolve=scope["resolve"]
        self.save=scope["save_import"]
        self.catalog=NS(read=AsyncMock(return_value=(('a','b'),('a','b'))))
        self.s=NS(get_bind=lambda:NS(dialect=NS(name="postgresql")),
            execute=AsyncMock(),flush=AsyncMock(),scalar=AsyncMock(side_effect=['read committed',None,False]))
        self.ctx=NS(session=self.s,trigger="activation",user_id=2,managed_internal_squads=('a','other'))

    async def place(self,rows):
        self.s.execute.side_effect=[None,NS(all=lambda:rows),None]
        return await self.resolve(self.ctx,catalog=self.catalog,limit=1)

    async def test_last_slot(self):
        result=await self.place([(1,'a',True)])
        self.assertEqual(result.extra_internal_squads,('b',))
        self.assertEqual(result.removed_internal_squads,('a',))
        self.assertIn("pg_advisory_xact_lock",self.s.execute.await_args_list[0].args[0])

    async def test_renew(self):
        self.ctx.trigger="extension"
        result=await self.place([(2,'b',True)])
        self.assertEqual(result.extra_internal_squads,('b',))

    async def test_full(self):
        with self.assertRaisesRegex(RuntimeError,'capacity'):
            await self.place([(1,'a',True),(3,'b',True)])
        self.assertEqual(self.s.execute.await_count,2)

    async def test_service(self):
        self.ctx.managed_internal_squads=('bridge',)
        self.assertIsNone(await self.place([]))
        self.s.execute.assert_not_awaited()

    async def test_missing(self):
        self.s.scalar.side_effect=['read committed',None,True]
        with self.assertRaisesRegex(RuntimeError,'Import'):
            await self.place([])

    async def test_outage(self):
        self.catalog.read.side_effect=TimeoutError
        with self.assertRaises(TimeoutError):
            await self.place([])
        self.s.execute.assert_not_awaited()

    async def test_import(self):
        factory=MagicMock()
        self.s.begin=MagicMock()
        factory.return_value.__aenter__.return_value=self.s
        users={(1,"foo")}
        for existing,expected in [([],1),([(1,'a')],0),([(1,'b')],None)]:
            self.s.scalar.side_effect=['read committed']
            self.s.execute.side_effect=[None,NS(all=lambda:list(users)),NS(all=lambda:existing),None]
            call=self.save(NS(session_factory=factory),users,{1:"a"})
            if expected is None:
                with self.assertRaisesRegex(RuntimeError,'Conflicting'):
                    await call
            else:
                self.assertEqual(await call,expected)
