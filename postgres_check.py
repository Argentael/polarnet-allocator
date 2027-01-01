"""Run only on a disposable PostgreSQL database via ALLOCATOR_TEST_URL."""
import asyncio, os, sys, secrets
from types import SimpleNamespace as NS
from pathlib import Path
from unittest.mock import patch, AsyncMock
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
import policy, monitor

async def main():
    scope = dict(__package__="fixture")
    core = None
    if os.getenv("MINISHOP_BACKEND"):
        sys.path.insert(0, os.environ["MINISHOP_BACKEND"])
        from bot.infra import panel_squads as core
    with patch.dict(sys.modules,{"bot.infra.panel_squads":core or NS(PanelSquadResolution=NS),
                                  "fixture.policy":policy}):
        exec(Path("allocation.py").read_text(), scope)
    sys.modules["fixture.allocation"]=NS(**scope)
    import discovery
    sys.modules["fixture.discovery"]=discovery
    runtime=dict(__package__="fixture")
    exec(Path("runtime.py").read_text(),runtime)
    sys.modules["fixture.runtime"]=NS(**runtime)
    schema = "test_allocator_"+secrets.token_hex(8)
    db = create_async_engine(os.environ["ALLOCATOR_TEST_URL"],pool_size=20,
        connect_args={"server_settings":{"search_path":schema}})
    sessions = async_sessionmaker(db)
    async with db.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
        await conn.execute(text("CREATE TABLE subscriptions(user_id bigint,panel_user_uuid text,is_active boolean,suspended_at timestamptz,end_date timestamptz)"))
        for fn in ["upgrade","config_upgrade"]*2:
            await conn.run_sync(scope[fn])
            await conn.run_sync(monitor.alerts_upgrade)
            await conn.run_sync(runtime["upgrade"])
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
        catalog=NS(read=AsyncMock(return_value=(("a",),("a",))))
        async with sessions() as s:
            assert not await runtime["enabled"](s)
            assert not await runtime["route"](NS(session=s,managed_internal_squads=("a",)),catalog=None,limit=1)
        # A is full. Two simultaneous signups compete for the last slot in B.
        both=NS(read=AsyncMock(return_value=(("a","b"),("a","b"))))
        async def signup(uid, trigger="activation"):
            async with sessions() as session,session.begin():
                event=NS(session=session,user_id=uid,managed_internal_squads=("a","service"),trigger=trigger)
                try:
                    result=await scope["resolve"](event,catalog=both,limit=100)
                except RuntimeError as err:
                    if str(err)!="POLARNET capacity exhausted":
                        raise
                    return None
                assert "service" not in result.removed_internal_squads
                return result.extra_internal_squads[0]
        assert await signup(26,"extension")=="a"
        winners=await asyncio.gather(signup(27),signup(28))
        assert winners.count("b")==1 and winners.count(None)==1
        assert await signup(27+winners.index("b"),"extension")=="b"
        print("PASS: A full, B assigned once, extension sticky, service preserved")
        async with sessions() as s,s.begin():
            await s.execute(text("DELETE FROM ext_polarnet_allocator_slots"))
            await s.execute(text("UPDATE subscriptions SET end_date=now()+interval '1 day'"))
        runtime["Catalog"]=lambda panel:both
        runtime["scan"]=AsyncMock(return_value=({(25,"user25")},{25:"a"}))
        ctx.services={"panel_service":None}
        assert await runtime["change"](ctx,42,True,0)==1
        async def hold(uid):
            return await runtime["reserve"](ctx,both,uid,("a",),100)
        results=await asyncio.gather(*(hold(i) for i in range(50,70)))
        assert sum(map(bool,results))==1
        winner=next(i for i,v in enumerate(results) if v)
        await runtime["release"](ctx,50+winner,results[winner])
        assert await hold(50+winner)
        assert await hold(50+winner)
        assert await hold(25)
        # A renewal must keep its place even if the original subscription expires
        # while the buyer is still paying. B is already reserved by another user.
        async with sessions() as s, s.begin():
            await s.execute(text("UPDATE subscriptions SET end_date=now()-interval '1 second'"))
        assert not await hold(101), "renewal lost its place during checkout"
        assert await hold(25)
        async with sessions() as s, s.begin():
            await s.execute(text("UPDATE subscriptions SET end_date=now()+interval '1 day'"))
        print("PASS: renewal protected across expiry")
        async with sessions() as s:
            assert len(await runtime["journal"](s))==4
        if core:
            async def resolver(event):
                return await runtime["route"](event, catalog=both, limit=100)
            core.register_panel_squads_resolver(resolver)
            try:
                for trigger in ("create", "activation", "extension", "switch", "sync"):
                    async with sessions() as s, s.begin():
                        event = core.PanelSquadResolutionContext(
                            s, 50+winner, None, None, None, None, ("a","service"), trigger, False)
                        decision = await core.resolve_panel_squads(event)
                        assert decision.effective_squads(event.managed_internal_squads) == ("service","b")
                print("PASS: MiniShop resolver, five triggers, service preserved")
            finally:
                core.reset_panel_squads_resolvers()
        await runtime["change"](ctx,42,False,None)
        assert await hold(100)
        try:
            await runtime["change"](ctx,42,True,0)
        except ValueError:
            pass
        else:
            raise AssertionError("Stale activation")
        runtime["scan"].return_value=({(25,"user25")},{25:"b"})
        try:
            await runtime["change"](ctx,42,True,2)
        except RuntimeError:
            pass
        else:
            raise AssertionError("Conflicting import")
        async with sessions() as s:
            assert not await runtime["enabled"](s)
        print("PASS: atomic import, 20 checkout attempts / 1 winner, stop and stale enable")
        monitor.authorized=AsyncMock(return_value=True)
        ctx.bot=NS(send_message=AsyncMock())
        await monitor.subscribe(ctx,42,True)
        full=dict(rows=[],free=0)
        async def notify():
            await monitor.deliver(ctx,42,full,False)
        await asyncio.gather(*(notify() for _ in range(8)))
        await notify()
        assert ctx.bot.send_message.await_count==1
        ctx.bot.send_message.side_effect=TimeoutError()
        try:
            await monitor.deliver(ctx,42,None,False)
        except TimeoutError:
            pass
        else:
            raise AssertionError("Expected failed delivery")
        ctx.bot.send_message.side_effect=None
        await monitor.deliver(ctx,42,None,False)
        await monitor.deliver(ctx,42,None,False)
        assert ctx.bot.send_message.await_count==3
        monitor.authorized.return_value=False
        await notify()
        assert ctx.bot.send_message.await_count==3
        monitor.authorized.return_value=True
        await monitor.subscribe(ctx,42,False)
        await notify()
        assert ctx.bot.send_message.await_count==3
        print("PASS: preflight, 8 concurrent alerts / 1 delivery, retry, unsubscribe")
        print("PASS: reservations, no double count, stale preview rejected, reuse after expiry")
        print("PASS: migrations, capacity override, 20 contenders / 1 winner, released slot, retry")
    finally:
        async with db.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await db.dispose()

if __name__=="__main__":
    asyncio.run(main())
