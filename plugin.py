"""Simulation only. Never register a subscription resolver in this build."""
import asyncio
from collections import Counter
from aiogram.filters import Command
from sqlalchemy import text
from bot.plugins.spec import Plugin
from .discovery import Catalog, forecast
from .settings import LIMIT

ACTIVE = """SELECT DISTINCT user_id, panel_user_uuid FROM subscriptions
WHERE is_active IS TRUE AND suspended_at IS NULL AND end_date > statement_timestamp()"""

async def preview(ctx, limit):
    panel = ctx.services["panel_service"]
    pool, ready = await Catalog(panel).read()
    async with ctx.session_factory() as session:
        users = (await session.execute(text(ACTIVE))).all()
    counts = Counter()
    seen = set()
    for uid, key in users:
        if uid in seen or not key:
            raise ValueError("Ambiguous subscription")
        seen.add(uid)
        user = await panel.get_user_by_uuid(str(key), use_cache=False)
        from bot.services.subscription_service_impl.squad_overrides import normalize_panel_internal_squad_uuids
        groups = normalize_panel_internal_squad_uuids(user)
        if not groups:
            raise ValueError("Unknown group")
        match = set(groups).intersection(pool)
        if len(match)!=1:
            raise ValueError("Missing or duplicate customer assignment")
        counts[match.pop()] += 1
    names = {r["uuid"]:r["name"] for r in await panel.get_internal_squads(fresh=True)
             if r.get("uuid") in pool}
    selected = forecast(ready, counts, limit)
    lines = [f"{names[q]}  {counts[q]}/{limit}" + ("" if q in ready else " (недоступен)") for q in pool]
    lines.append("Следующий — " + (names[selected] if selected else "нет доступных мест"))
    return "Симуляция • MiniShop\n" + "\n".join(lines)

class Allocator(Plugin):
    name="polarnet-allocator"
    version="0.1.0-alpha.2"
    plugin_api_min_version=plugin_api_max_version=1
    def setup_bot(self,ctx,*,user_root,admin_root):
        lock=asyncio.Lock()
        async def report(message):
            if message.chat.type!="private" or lock.locked():
                return
            async with lock:
                try:
                    parts=message.text.split()
                    limit=int(parts[1]) if len(parts)==2 else LIMIT
                    if not 1<=limit<=100000 or len(parts)>2:
                        raise ValueError()
                    result=await asyncio.wait_for(preview(ctx,limit),20)
                except asyncio.TimeoutError:
                    result="Панель не ответила за 20 секунд. Прогноз отменён."
                except Exception:
                    result="Прогноз отменён. Проверьте лимит, доступ к панели и назначения."
                await message.answer(result[:4000],parse_mode=None)
        admin_root.message.register(report, Command("allocator"))
