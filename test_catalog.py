from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from discovery import Catalog
from test_discovery import row

class Tests(IsolatedAsyncioTestCase):
    async def test_refresh(self):
        api=AsyncMock()
        items=[dict(row('02',2),inbounds=[]),dict(row('01',1),inbounds=[{}])]
        api.get_internal_squads.return_value=items
        api.get_internal_squad_accessible_nodes.return_value=[{}]
        c=Catalog(api)
        pool,ready=await c.read()
        self.assertEqual(ready,pool[:1])
        await c.read()
        api.get_internal_squads.assert_awaited_once_with(fresh=True)
        c.until=0
        api.get_internal_squads.return_value=None
        with self.assertRaises(ValueError): await c.read()
        api.get_internal_squads.return_value=items
        api.get_internal_squad_accessible_nodes.return_value=[]
        self.assertEqual((await c.read())[1],())

    async def test_full(self):
        from discovery import forecast
        self.assertIsNone(forecast(['a'],{'a':100},100))
        self.assertEqual(forecast(['a','b'],{'a':100},100),'b')
        self.assertEqual(forecast(['a','b'],{'a':99},100),'a')

    async def test_diagnostics(self):
        api=AsyncMock()
        api.get_internal_squads.return_value=[dict(row(f"{n:02}",n), inbounds=[] if n==1 else [{}]) for n in range(1,6)]
        api.get_internal_squad_accessible_nodes.side_effect=[None,[],[{"uuid":"xyz"}],[{"nodeUuid":"xyz"}]]
        c=Catalog(api)
        pool,ready=await c.read()
        self.assertEqual(ready,pool[-2:])
        diag=[c.diagnostics[key] for key in pool]
        self.assertEqual(len(set(d["reason"] for d in diag[:3])),3)
        self.assertEqual(diag[3]["shared"],["ACCESS-CUSTOMERS-05"])
        self.assertNotIn("xyz",str(diag))
