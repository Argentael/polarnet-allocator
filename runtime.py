"""Persistent switch shared by backend and worker. Disabled on first migration."""
import uuid
from sqlalchemy import text
from .allocation import lock, scan, import_locked, TABLE
from .discovery import Catalog

STATE = "ext_polarnet_allocator_runtime"
EVENTS = "ext_polarnet_allocator_events"


def upgrade(conn):
    conn.execute(text(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS ticket text"))
    conn.execute(text(f"""CREATE TABLE IF NOT EXISTS {STATE}(
        singleton boolean PRIMARY KEY CHECK(singleton),
        enabled boolean NOT NULL DEFAULT false, revision bigint NOT NULL DEFAULT 0)"""))
    conn.execute(text(f"INSERT INTO {STATE}(singleton) VALUES(true) ON CONFLICT DO NOTHING"))
    conn.execute(text(f"""CREATE TABLE IF NOT EXISTS {EVENTS}(
        id bigserial PRIMARY KEY, happened timestamptz NOT NULL DEFAULT clock_timestamp(),
        actor bigint, event text NOT NULL, squad text, detail text)"""))


async def state(session):
    row = (await session.execute(text(f"SELECT enabled,revision FROM {STATE}"))).one()
    return row[0], row[1]


async def enabled(session):
    return (await state(session))[0]


async def journal(session):
    rows = (await session.execute(text(f"""SELECT id,happened,actor,event,squad,detail
        FROM {EVENTS} ORDER BY id DESC LIMIT 30"""))).mappings()
    return [dict(row, happened=row["happened"].isoformat()) for row in rows]


async def change(ctx, actor, turn_on, revision):
    if turn_on:
        catalog = Catalog(ctx.services["panel_service"])
        pool, ready = await catalog.read()
        if not ready:
            raise ValueError("No ready squads")
        users, assignments = await scan(ctx,pool)
        if set(assignments.values()) - set(ready):
            raise ValueError("Active squad unavailable")
    async with ctx.session_factory() as s, s.begin():
        await lock(s)
        current, rev = await state(s)
        imported = 0
        if turn_on:
            if current or revision != rev:
                raise ValueError("Refresh before enabling")
            imported = await import_locked(s, users, assignments)
            stale = (await s.execute(text(f"""SELECT uid,squad FROM {TABLE}
                WHERE hold_until>statement_timestamp()"""))).all()
            if any(q not in ready or assignments.get(uid,q)!=q for uid,q in stale):
                raise ValueError("Check existing reservations")
        await s.execute(text(f"UPDATE {STATE} SET enabled=:active,revision=revision+1"),
                        {"active":turn_on})
        await s.execute(text(f"""INSERT INTO {EVENTS}(actor,event,detail)
            VALUES (:uid,:event,:detail)"""),dict(uid=actor,event="enable" if turn_on else "stop",
            detail=f"Проверено {len(users)} · импортировано {imported}" if turn_on else None))
        return imported


async def route(event, *, catalog, limit):
    from .allocation import resolve
    if not event.managed_internal_squads or not await enabled(event.session):
        return None
    return await resolve(event, catalog=catalog, limit=limit, check_mode=enabled)


async def reserve(ctx, catalog, uid, squads, default):
    from .allocation import resolve
    from types import SimpleNamespace
    async with ctx.session_factory() as s, s.begin():
        if not await enabled(s):
            return True
        ticket=uuid.uuid4().hex
        event=SimpleNamespace(ticket=ticket,session=s,user_id=uid,managed_internal_squads=squads,trigger="checkout")
        try:
            decision=await resolve(event,catalog=catalog,limit=default,check_mode=enabled)
        except RuntimeError as err:
            if str(err)=="POLARNET capacity exhausted":
                return False
            raise
    return ticket if decision is not None else True


async def release(ctx, uid, ticket):
    from .allocation import ACTIVE
    async with ctx.session_factory() as s, s.begin():
        await lock(s)
        result=await s.execute(text(f"""UPDATE {TABLE} SET ticket=NULL,hold_until='-infinity'
            WHERE uid=:uid AND ticket=:ticket AND NOT EXISTS
            (SELECT 1 FROM ({ACTIVE}) a WHERE a.user_id=:uid)"""),dict(uid=uid,ticket=ticket))
        if result.rowcount:
            await s.execute(text(f"INSERT INTO {EVENTS}(actor,event) VALUES (:uid,'release')"),dict(uid=uid))
