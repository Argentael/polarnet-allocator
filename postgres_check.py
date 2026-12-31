"""Run only on a disposable PostgreSQL database via ALLOCATOR_TEST_URL."""
import asyncio, os, sys, secrets
from types import SimpleNamespace as NS
from pathlib import Path
from unittest.mock import patch, AsyncMock
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
import policy

async def main():
    scope = dict(__package__="fixture")
    with patch.dict(sys.modules,{"bot.infra.panel_squads":NS(PanelSquadResolution=NS),
                                  "fixture.policy":policy}):
        exec(Path("allocation.py").read_text(), scope)
    schema = "test_allocator_"+secrets.token_hex(8)
    db = create_async_engine(os.environ["ALLOCATOR_TEST_URL"],pool_size=20,
        connect_args={"server_settings":{"search_path":schema}})
    sessions = async_sessionmaker(db)
    async with db.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
        await conn.execute(text("CREATE TABLE subscriptions(user_id bigint,panel_user_uuid text,is_active boolean,suspended_at timestamptz,end_date timestamptz)"))
        for fn in ["upgrade","config_upgrade"]*2:
            await conn.run_sync(scope[fn])
    async def place(uid):
        async with sessions() as session,session.begin():
            ctx = NS(session=session,user_id=uid,managed_internal_squads=('a',),trigger='activation')
            catalog = NS(read=AsyncMock(return_value=(('a',),('a',))))
            try:
                await scope["resolve"](ctx,catalog=catalog,limit=100)
                return 1
            except RuntimeError as err:
                if str(err) != 'POLARNET capacity exhausted':
                    raise
                return 0
    try:
        async with sessions() as s,s.begin():
            await scope["set_capacity"](s,1)
        assert sum(await asyncio.gather(*(place(i) for i in range(20)))) == 1
        async with sessions() as s,s.begin():
            assert await s.scalar(text("SELECT count(*) FROM ext_polarnet_allocator_slots"))==1
            await s.execute(text("UPDATE ext_polarnet_allocator_slots SET hold_until=now()-interval '1 minute'"))
        assert await place(25)==1
        assert await place(25)==1
        assert await place(26)==0
        ctx=NS(session_factory=sessions)
        async def held(users=set(),assignments=None):
            return await scope["reservations"](ctx,users,assignments or {},("a",))
        assert await held()=={"a":1}
        async with sessions() as s,s.begin():
            await s.execute(text("INSERT INTO subscriptions VALUES (25,'user25',true,NULL,now()+interval '1 day')"))
        assert not await held({(25,"user25")},{25:"a"})
        for users,assignments in [(set(),{}),({(25,"user25")},{25:"b"})]:
            try:
                await held(users,assignments)
            except RuntimeError:
                pass
            else:
                raise AssertionError("Inconsistent preview accepted")
        async with sessions() as s,s.begin():
            await s.execute(text("UPDATE subscriptions SET end_date=now()-interval '1 day'"))
            await s.execute(text("UPDATE ext_polarnet_allocator_slots SET hold_until=now()-interval '3 minutes'"))
        assert not await held()
        assert await place(26)==1
        print("PASS: reservations, no double count, stale preview rejected, reuse after expiry")
        print("PASS: migrations, capacity override, 20 contenders / 1 winner, released slot, retry")
    finally:
        async with db.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await db.dispose()

if __name__=="__main__":
    asyncio.run(main())
