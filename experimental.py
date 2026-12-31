import asyncio
from sqlalchemy import text
from bot.infra.panel_squads import PanelSquadResolution, register_panel_squads_resolver
from .policy import choose
from .discovery import Catalog
from functools import partial

async def resolve(ctx, *, catalog, LIMIT):
    POOL, ready = await asyncio.wait_for(catalog.read(), 8)
    s=ctx.session
    if s.get_bind().dialect.name!='postgresql':
        raise RuntimeError('PostgreSQL required')
    if (await s.scalar(text("SHOW transaction_isolation")))!='read committed':
        raise RuntimeError('READ COMMITTED required')
    await s.execute(text('SELECT pg_advisory_xact_lock(170308,391)'))
    await s.flush()
    rows=(await s.execute(text("""
        SELECT a.uid,a.squad, (a.hold_until>statement_timestamp() OR EXISTS (
          SELECT 1 FROM subscriptions s WHERE s.user_id=a.uid
          AND s.is_active IS TRUE AND s.suspended_at IS NULL
          AND s.end_date>statement_timestamp())) AS occupied
        FROM polarnet_slots a
    """))).all()
    counts={}
    prev=None
    occupied=False
    for uid,q,live in rows:
        if live:
            counts[q]=counts.get(q,0)+1
        if uid==ctx.user_id:
            prev,occupied=q,live
    if prev is None and await s.scalar(text("SELECT EXISTS (SELECT 1 FROM subscriptions WHERE user_id=:uid AND is_active IS TRUE AND suspended_at IS NULL AND end_date>statement_timestamp())"),dict(uid=ctx.user_id)) and ctx.trigger=="sync":
        raise RuntimeError("Import existing memberships before sync")
    if ctx.trigger=='sync' and not occupied:
        return PanelSquadResolution(removed_internal_squads=POOL)
    if occupied and prev not in POOL:
        raise RuntimeError("Active squad missing from configuration")
    picked=prev if occupied else choose(ready,counts,prev,occupied,LIMIT)
    if ctx.trigger!='sync':
        await s.execute(text("""
          INSERT INTO polarnet_slots(uid,squad,hold_until)
          VALUES (:uid,:q,statement_timestamp()+interval '2 minutes')
          ON CONFLICT(uid) DO UPDATE SET squad=excluded.squad,hold_until=excluded.hold_until
        """),dict(uid=ctx.user_id,q=picked))
    return PanelSquadResolution(extra_internal_squads=(picked,),
        removed_internal_squads=tuple(q for q in POOL if q!=picked))


async def bootstrap(session, panel, pool):
    """Staging only. Caller owns transaction and rollback on failure."""
    from . import ACTIVE
    from bot.services.subscription_service_impl.squad_overrides import normalize_panel_internal_squad_uuids
    await session.execute(text('SELECT pg_advisory_xact_lock(170308,391)'))
    await session.execute(text("""CREATE TABLE IF NOT EXISTS polarnet_slots(
        uid bigint PRIMARY KEY, squad text NOT NULL,
        hold_until timestamptz NOT NULL DEFAULT '-infinity')"""))
    for uid,key in (await session.execute(text(ACTIVE))).all():
        if not key:
            raise ValueError("Missing panel identity")
        user=await asyncio.wait_for(panel.get_user_by_uuid(str(key),use_cache=False),5)
        matches=set(normalize_panel_internal_squad_uuids(user) or ()).intersection(pool)
        if len(matches)!=1:
            raise ValueError("Ambiguous assignment")
        q=matches.pop()
        await session.execute(text("INSERT INTO polarnet_slots(uid,squad) VALUES (:u,:q) ON CONFLICT(uid) DO NOTHING"),dict(u=uid,q=q))
        if await session.scalar(text("SELECT squad FROM polarnet_slots WHERE uid=:u"),dict(u=uid))!=q:
            raise ValueError("Existing assignment conflict")
