"""Transactional placement. The caller owns commit and rollback."""
import asyncio
from collections import Counter
from sqlalchemy import text
from bot.infra.panel_squads import PanelSquadResolution
from .policy import choose

ACTIVE = """SELECT DISTINCT user_id, panel_user_uuid FROM subscriptions
WHERE is_active IS TRUE AND suspended_at IS NULL AND end_date > statement_timestamp()"""
LOCK = "SELECT pg_advisory_xact_lock(170308,391)"
TABLE = "ext_polarnet_allocator_slots"

def upgrade(conn):
    conn.execute(text(f"""CREATE TABLE IF NOT EXISTS {TABLE}(
        uid bigint PRIMARY KEY, squad text NOT NULL,
        hold_until timestamptz NOT NULL DEFAULT '-infinity')"""))

async def lock(session):
    if session.get_bind().dialect.name != 'postgresql':
        raise RuntimeError("PostgreSQL required")
    if await session.scalar(text("SHOW transaction_isolation")) != 'read committed':
        raise RuntimeError("READ COMMITTED required")
    await session.execute(text(LOCK))

async def scan(ctx, pool):
    from bot.services.subscription_service_impl.squad_overrides import normalize_panel_internal_squad_uuids
    panel = ctx.services["panel_service"]
    async with ctx.session_factory() as s:
        users = set((await s.execute(text(ACTIVE))).all())
    assignments = {}
    for uid, key in users:
        if uid in assignments or not key:
            raise ValueError("Ambiguous user")
        user = await panel.get_user_by_uuid(str(key), use_cache=False)
        matches = set(normalize_panel_internal_squad_uuids(user) or ()).intersection(pool)
        if len(matches) != 1:
            raise ValueError("Expected one customer squad")
        assignments[uid] = matches.pop()
    return users, assignments

async def save_import(ctx, users, assignments):
    async with ctx.session_factory() as s, s.begin():
        await lock(s)
        return await import_locked(s,users,assignments)

async def import_locked(s,users,assignments):
    if set((await s.execute(text(ACTIVE))).all()) != users:
        raise RuntimeError("Subscriptions changed during import")
    existing = dict((await s.execute(text(f"SELECT uid,squad FROM {TABLE}"))).all())
    if any(existing.get(u,q) != q for u,q in assignments.items()):
        raise RuntimeError("Conflicting assignment")
    new = [dict(uid=u,q=q) for u,q in assignments.items() if u not in existing]
    if new:
        await s.execute(text(f"INSERT INTO {TABLE}(uid,squad) VALUES (:uid,:q)"),new)
    return len(new)

async def resolve(ctx, *, catalog, limit, check_mode=None):
    pool, ready = await asyncio.wait_for(catalog.read(), 8)
    if not set(ctx.managed_internal_squads).intersection(pool):
        return None
    s = ctx.session
    await lock(s)
    if check_mode and not await check_mode(s):
        return None
    await s.flush()
    limit = await capacity(s,limit)
    missing = await s.scalar(text(f"""SELECT EXISTS (
        SELECT 1 FROM ({ACTIVE}) a LEFT JOIN {TABLE} b ON b.uid=a.user_id
        WHERE b.uid IS NULL AND a.user_id<>:uid)"""),dict(uid=ctx.user_id))
    if missing:
        raise RuntimeError("Import existing subscriptions first")
    rows = (await s.execute(text(f"""SELECT b.uid,b.squad,
        b.hold_until>statement_timestamp() OR EXISTS (
        SELECT 1 FROM ({ACTIVE}) a WHERE a.user_id=b.uid)
        FROM {TABLE} b"""))).all()
    counts = Counter(q for _,q,live in rows if live)
    prev, live = next(((q,b) for u,q,b in rows if u==ctx.user_id),(None,False))
    if any(active and squad not in pool for _,squad,active in rows):
        raise RuntimeError("Reserved or active squad missing")
    if ctx.trigger=="checkout" and live:
        # Active subscriptions may have no live hold. Protect renewals too.
        if check_mode:
            await s.execute(text(f"""UPDATE {TABLE} SET ticket=NULL,
                hold_until=greatest(hold_until,statement_timestamp()+interval '15 minutes')
                WHERE uid=:uid"""),dict(uid=ctx.user_id))
        return None
    if ctx.trigger == "sync" and not live:
        if prev is None:
            raise RuntimeError("Unknown user during sync")
        return PanelSquadResolution(removed_internal_squads=pool)
    picked = prev if live else choose(ready,counts,prev,False,limit)
    if ctx.trigger != "sync":
        duration = 900 if ctx.trigger=="checkout" else 120
        await s.execute(text(f"""INSERT INTO {TABLE}(uid,squad,hold_until)
          VALUES (:uid,:q,statement_timestamp()+interval '1 second' * :seconds)
          ON CONFLICT(uid) DO UPDATE SET squad=excluded.squad,hold_until=excluded.hold_until,ticket=NULL
        """),dict(uid=ctx.user_id,q=picked,seconds=duration))
        if check_mode:
            await s.execute(text(f"UPDATE {TABLE} SET ticket=:ticket WHERE uid=:uid"),
                dict(uid=ctx.user_id,ticket=getattr(ctx,"ticket",None)))
            from .runtime import EVENTS
            await s.execute(text(f"""INSERT INTO {EVENTS}(actor,event,squad,detail)
                VALUES (:uid,:event,:q,:label)"""),dict(uid=ctx.user_id,event=ctx.trigger,q=picked,
                label=getattr(catalog,"names",{}).get(picked)))
    return PanelSquadResolution(extra_internal_squads=(picked,),
        removed_internal_squads=tuple(q for q in pool if q!=picked))

CONFIG = "ext_polarnet_allocator_config"

def config_upgrade(conn):
    conn.execute(text(f"""CREATE TABLE IF NOT EXISTS {CONFIG}(
        singleton boolean PRIMARY KEY CHECK(singleton),
        capacity integer NOT NULL CHECK(capacity BETWEEN 1 AND 100000))"""))

async def capacity(session, default):
    return await session.scalar(text(f"SELECT capacity FROM {CONFIG}")) or default

async def set_capacity(session, value):
    if type(value) is not int or not 1 <= value <= 100000:
        raise ValueError("Invalid capacity")
    await lock(session)
    await session.execute(text(f"""INSERT INTO {CONFIG} VALUES (true,:value)
        ON CONFLICT(singleton) DO UPDATE SET capacity=excluded.capacity"""),dict(value=value))

async def reservations(ctx, users, assignments, pool):
    """Read only. Reject a mixed snapshot instead of offering a stale next slot."""
    async with ctx.session_factory() as s:
        rows = (await s.execute(text(f"""
            SELECT a.user_id, a.panel_user_uuid, b.uid, b.squad,
                   b.hold_until > statement_timestamp() AS held
            FROM ({ACTIVE}) a FULL JOIN {TABLE} b ON b.uid = a.user_id
            WHERE a.user_id IS NOT NULL OR b.hold_until > statement_timestamp()
        """))).all()
    if {(u,key) for u,key,_,_,_ in rows if u is not None} != users:
        raise RuntimeError("Subscriptions changed during preview")
    held = Counter()
    for u,_,uid,q,locked in rows:
        if uid is None:
            continue  # simulation before first import
        if q not in pool or (u is not None and assignments.get(u) != q):
            raise RuntimeError("Check squad assignments before preview")
        if u is None and locked:
            held[q] += 1
    return held
