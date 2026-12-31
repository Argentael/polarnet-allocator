"""Simulation by default. Allocation requires an explicit staging build."""
import asyncio
from collections import Counter
from aiogram.filters import Command
from bot.plugins.spec import Plugin
from .discovery import Catalog, forecast
from .settings import LIMIT, ENABLED
from .allocation import scan, save_import, upgrade, resolve
from functools import partial

async def preview(ctx, limit, importing=False):
    panel = ctx.services["panel_service"]
    pool, ready = await Catalog(panel).read()
    if not pool:
        raise ValueError("No customer squads")
    users, assignments = await scan(ctx,pool)
    if importing:
        if ENABLED:
            return "Для импорта используйте сборку симуляции."
        n = await save_import(ctx,users,assignments)
        return f"Импортировано {n}. Проверено {len(users)}."
    counts = Counter(assignments.values())
    names = {r["uuid"]:r["name"] for r in await panel.get_internal_squads(fresh=True)
             if r.get("uuid") in pool}
    selected = forecast(ready, counts, limit)
    lines = [f"{names[q]}  {counts[q]}/{limit}" + ("" if q in ready else " (недоступен)") for q in pool]
    lines.append("Следующий — " + (names[selected] if selected else "нет доступных мест"))
    return "Симуляция • MiniShop\n" + "\n".join(lines)

class Allocator(Plugin):
    name="polarnet-allocator"
    version="0.2.0-alpha.1"
    plugin_api_min_version=plugin_api_max_version=1
    def migrations(self):
        from db.migrator import Migration
        return [Migration(self.name+".0001_slots","Create allocator slots",upgrade)]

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
                    importing=parts[1:]==["import","confirm"]
                    limit=int(parts[1]) if len(parts)==2 else LIMIT
                    if not 1<=limit<=100000 or (len(parts)>2 and not importing):
                        raise ValueError()
                    result=await asyncio.wait_for(preview(ctx,limit,importing),20)
                except asyncio.TimeoutError:
                    result="Панель не ответила за 20 секунд. Прогноз отменён."
                except Exception:
                    result="Прогноз отменён. Проверьте лимит, доступ к панели и назначения."
                await message.answer(result[:4000],parse_mode=None)
        admin_root.message.register(report, Command("allocator"))
