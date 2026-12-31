"""Simulation by default. Allocation requires an explicit staging build."""
import asyncio
from collections import Counter
from aiogram.filters import Command
from bot.plugins.spec import Plugin
from .discovery import Catalog, forecast
from .settings import LIMIT, ENABLED
from .allocation import scan, save_import, upgrade, resolve, config_upgrade, capacity, set_capacity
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
        if ENABLED:
            return "Для импорта используйте сборку симуляции."
        n = await save_import(ctx,users,assignments)
        return f"Импортировано {n}. Проверено {len(users)}."
    held = await reservations(ctx,users,assignments,pool)
    data = summarize(pool, ready, catalog.names, Counter(assignments.values()), held, limit)
    return data if detailed else data["report"]


class Allocator(Plugin):
    name="polarnet-allocator"
    version="0.2.0-alpha.4"
    plugin_api_min_version=plugin_api_max_version=1
    def migrations(self):
        from db.migrator import Migration
        from .monitor import alerts_upgrade
        return [Migration(self.name+".0001_slots","Create allocator slots",upgrade),
                Migration(self.name+".0002_config","Configure capacity",config_upgrade),
                Migration(self.name+".0003_alerts","Store Telegram alert state",alerts_upgrade)]

    def worker_tasks(self,ctx):
        from bot.plugins.spec import WorkerTaskSpec
        from .monitor import monitor
        if ctx.bot is None or ctx.session_factory is None:
            return []
        return [WorkerTaskSpec(name="polarnet-allocator-monitor",
            factory=partial(monitor, preview=preview, lab=ENABLED, default=LIMIT))]

    def setup_web(self,ctx,app,*,scope):
        if scope != "webapp":
            return
        from aiohttp import web
        from bot.app.web.admin_api_impl.auth import _require_admin_user_id
        if ENABLED:
            from .checkout import guard
            app.middlewares.append(guard(ctx, Catalog(ctx.services["panel_service"]), LIMIT))
        gate = asyncio.Lock()

        async def handler(request):
            _require_admin_user_id(request)
            if request.method == "POST":
                if request.content_type != "application/json":
                    raise web.HTTPUnsupportedMediaType()
                try:
                    body = await request.json()
                    value = body.get("limit") if isinstance(body,dict) else None
                    async with ctx.session_factory() as s, s.begin():
                        await set_capacity(s,value)
                except ValueError:
                    raise web.HTTPBadRequest()
            async with ctx.session_factory() as s:
                limit=await capacity(s,LIMIT)
            data={}
            if request.method=="GET" and request.query.get("preview")=="1":
                if gate.locked():
                    raise web.HTTPTooManyRequests()
                async with gate:
                    try:
                        data=await asyncio.wait_for(preview(ctx,limit,detailed=True),20)
                    except Exception:
                        raise web.HTTPServiceUnavailable() from None
            return web.json_response(dict(limit=limit,lab=ENABLED,**data),
                                     headers={"Cache-Control":"no-store"})

        path="/api/admin/polarnet-allocator"
        app.router.add_get(path,handler,allow_head=False)
        app.router.add_post(path,handler)

    def setup(self,ctx):
        if ENABLED:
            from bot.infra.panel_squads import register_panel_squads_resolver
            register_panel_squads_resolver(partial(resolve,catalog=Catalog(ctx.services["panel_service"]),limit=LIMIT))

    def setup_bot(self,ctx,*,user_root,admin_root):
        lock=asyncio.Lock()
        async def report(message):
            if message.chat.type!="private" or lock.locked():
                return
            async with lock:
                try:
                    parts=message.text.split()
                    if parts[1:] in (["alerts","on"],["alerts","off"]):
                        from .monitor import subscribe
                        result=await subscribe(ctx,message.from_user.id,parts[-1]=="on")
                        await message.answer(result,parse_mode=None)
                        return
                    importing=parts[1:]==["import","confirm"]
                    async with ctx.session_factory() as session:
                        limit=int(parts[1]) if len(parts)==2 else await capacity(session,LIMIT)
                    if not 1<=limit<=100000 or (len(parts)>2 and not importing):
                        raise ValueError()
                    result=await asyncio.wait_for(preview(ctx,limit,importing),20)
                except asyncio.TimeoutError:
                    result="Панель не ответила за 20 секунд. Прогноз отменён."
                except Exception:
                    result="Прогноз отменён. Проверьте лимит, доступ к панели и назначения."
                await message.answer(result[:4000],parse_mode=None)
        admin_root.message.register(report, Command("allocator"))
