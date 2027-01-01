"""Simulation by default. Shared transactional switch."""
import asyncio
from collections import Counter
from bot.plugins.spec import Plugin
from .discovery import Catalog, forecast
from .settings import LIMIT
from . import runtime
from .allocation import scan, save_import, upgrade, config_upgrade, capacity, set_capacity
from functools import partial

def summarize(pool, ready, names, counts, held, limit):
    selected = forecast(ready, counts + held, limit)
    rows, lines = [], []
    for q in pool:
        used = counts[q] + held[q]
        free = max(0, limit-used) if q in ready else 0
        state = ("offline" if q not in ready else "full" if used >= limit
                 else "critical" if used*100 >= limit*95
                 else "warning" if used*100 >= limit*80 else "ok")
        rows.append(dict(name=names[q],active=counts[q],reserved=held[q],free=free,
                         limit=limit,state=state,selected=q==selected))
        lines.append(f"{names[q]}  {counts[q]} активных · {held[q]} резерв · {free} свободно"
                     + (" (недоступен)" if q not in ready else ""))
    target = names[selected] if selected else None
    lines.append("Следующий — " + (target or "нет доступных мест"))
    return dict(rows=rows, next=target, free=sum(r["free"] for r in rows),
                report=f"Прогноз • лимит {limit}\n" + "\n".join(lines))


async def preview(ctx, limit, importing=False, *, detailed=False):
    from .allocation import reservations
    panel = ctx.services["panel_service"]
    catalog = Catalog(panel)
    pool, ready = await catalog.read()
    if not pool:
        raise ValueError("No customer squads")
    users, assignments = await scan(ctx,pool)
    if importing:
        async with ctx.session_factory() as session:
            if await runtime.enabled(session):
                return "Импорт доступен в симуляции."
        n = await save_import(ctx,users,assignments)
        return f"Импортировано {n}. Проверено {len(users)}."
    held = await reservations(ctx,users,assignments,pool)
    data = summarize(pool, ready, catalog.names, Counter(assignments.values()), held, limit)
    for uid,row in zip(pool,data["rows"]):
        row.update(catalog.diagnostics[uid])
    return data if detailed else data["report"]


class Allocator(Plugin):
    name="polarnet-allocator"
    version="0.3.0-beta.3"
    plugin_api_min_version=plugin_api_max_version=1
    def migrations(self):
        from db.migrator import Migration
        from .monitor import alerts_upgrade
        return [Migration(self.name+".0001_slots","Create allocator slots",upgrade),
                Migration(self.name+".0002_config","Configure capacity",config_upgrade),
                Migration(self.name+".0003_alerts","Store Telegram alert state",alerts_upgrade),
                Migration(self.name+".0004_runtime","Add mode and decision journal",runtime.upgrade)]

    def worker_tasks(self,ctx):
        from bot.plugins.spec import WorkerTaskSpec
        from .monitor import monitor
        if ctx.bot is None or ctx.session_factory is None:
            return []
        return [WorkerTaskSpec(name="polarnet-allocator-monitor",
            factory=partial(monitor, preview=preview, lab=runtime.enabled, default=LIMIT))]

    def setup_web(self,ctx,app,*,scope):
        if scope != "webapp":
            return
        from aiohttp import web
        from bot.app.web.admin_api_impl.auth import _require_admin_user_id
        from .checkout import guard
        app.middlewares.append(guard(ctx, Catalog(ctx.services["panel_service"]), LIMIT))
        gate = asyncio.Lock()

        async def handler(request):
            actor = _require_admin_user_id(request)
            if request.method == "POST":
                if request.content_type != "application/json":
                    raise web.HTTPUnsupportedMediaType()
                try:
                    body = await request.json()
                    if not isinstance(body,dict):
                        raise ValueError()
                    action=body.get("action","save")
                    if action=="stop":
                        await runtime.change(ctx,actor,False,None)
                    elif action=="enable":
                        if body.get("confirm")!="ALLOCATE" or type(body.get("revision")) is not int:
                            raise ValueError()
                        try:
                            await asyncio.wait_for(runtime.change(ctx,actor,True,body["revision"]),30)
                        except (ValueError,RuntimeError,TimeoutError):
                            raise web.HTTPConflict() from None
                    elif action=="save":
                        async with ctx.session_factory() as s, s.begin():
                            await set_capacity(s,body.get("limit"))
                    else:
                        raise ValueError()
                except ValueError:
                    raise web.HTTPBadRequest()
            async with ctx.session_factory() as s:
                limit=await capacity(s,LIMIT)
                active,revision=await runtime.state(s)
                events=await runtime.journal(s)
            data={}
            if request.method=="GET" and request.query.get("preview")=="1":
                if gate.locked():
                    raise web.HTTPTooManyRequests()
                async with gate:
                    try:
                        data=await asyncio.wait_for(preview(ctx,limit,detailed=True),20)
                    except Exception:
                        raise web.HTTPServiceUnavailable() from None
            return web.json_response(dict(limit=limit,lab=active,revision=revision,events=events,**data),
                                     headers={"Cache-Control":"no-store"})

        path="/api/admin/polarnet-allocator"
        app.router.add_get(path,handler,allow_head=False)
        app.router.add_post(path,handler)

    def setup(self,ctx):
        from bot.infra.panel_squads import register_panel_squads_resolver
        register_panel_squads_resolver(partial(runtime.route,catalog=Catalog(ctx.services["panel_service"]),limit=LIMIT))

    def setup_bot(self,ctx,*,user_root,admin_root):
        from .telegram_ui import attach
        attach(admin_root, ctx, preview, capacity, LIMIT, runtime.enabled)
