"""Opt-in Telegram capacity notifications, persisted per administrator."""
import asyncio
import json
import logging
from sqlalchemy import text

LOG = logging.getLogger(__name__)
ALERTS = "ext_polarnet_allocator_alerts"


def alerts_upgrade(conn):
    conn.execute(text(f"""CREATE TABLE IF NOT EXISTS {ALERTS}(
        recipient bigint PRIMARY KEY, snapshot text NOT NULL DEFAULT '{{}}')"""))


async def authorized(session, uid):
    from bot.services.account_roles import is_admin
    from db.dal.user_reads_dal import get_user_by_telegram_id
    if uid <= 0:
        return False
    account = await get_user_by_telegram_id(session, uid)
    return bool(account and not account.is_banned and await is_admin(session, int(account.user_id)))


async def subscribed(session, uid):
    return bool(await session.scalar(text(
        f"SELECT 1 FROM {ALERTS} WHERE recipient=:id"), {"id": uid}))


async def subscribe(ctx, uid, enable):
    async with ctx.session_factory() as session, session.begin():
        if not await authorized(session, uid):
            raise PermissionError("Administrator access required")
        query = (f"INSERT INTO {ALERTS}(recipient) VALUES (:id) ON CONFLICT DO NOTHING"
                 if enable else f"DELETE FROM {ALERTS} WHERE recipient=:id")
        await session.execute(text(query), {"id": uid})
    return "Уведомления включены. Проверка каждые 5 минут." if enable else "Уведомления отключены."


def changes(previous, report):
    labels = {"warning": "от 80%", "critical": "от 95%", "full": "заполнен",
              "offline": "недоступен", "ok": "снова доступен"}
    state, lines = {}, []
    for row in report["rows"]:
        key, value = row["name"], row["state"]
        state[key] = value
        if previous.get(key, "ok") != value:
            used = row["active"] + row["reserved"]
            lines.append(f"{key} · {labels[value]} · {used}/{row['limit']}")
    state["empty"] = report["free"] == 0
    if state["empty"] != previous.get("empty", False):
        lines.insert(0, "Нет доступных мест для новых клиентов." if state["empty"]
                     else "Снова есть места для новых клиентов.")
    if previous.get("error"):
        lines.insert(0,"Проверка распределения восстановлена.")
    return state, lines


async def deliver(ctx, recipient, report, lab):
    async with ctx.session_factory() as s, s.begin():
        raw = await s.scalar(text(f"""SELECT snapshot FROM {ALERTS}
            WHERE recipient=:id FOR UPDATE SKIP LOCKED"""), {"id": recipient})
        if raw is None or not await authorized(s, recipient):
            return
        before = json.loads(raw)
        if report is None:
            current = dict(before, error=True)
            lines = [] if before.get("error") else ["Не удалось проверить сквады. Проверьте /allocator."]
        else:
            current, lines = changes(before, report)
        if lines:
            title = "🐻 POLARNET · " + ("Распределение" if lab else "Симуляция")
            await asyncio.wait_for(ctx.bot.send_message(
                recipient, (title+"\n\n"+"\n".join(lines))[:3900], parse_mode=None), 8)
        if current != before:
            await s.execute(text(f"UPDATE {ALERTS} SET snapshot=:value WHERE recipient=:id"),
                            dict(value=json.dumps(current), id=recipient))


async def tick(ctx, preview, lab, default):
    from .allocation import capacity
    async with ctx.session_factory() as s:
        recipients = set((await s.execute(text(f"SELECT recipient FROM {ALERTS}"))).scalars())
        recipients = [uid for uid in recipients if await authorized(s, uid)]
        if not recipients:
            return
        limit = await capacity(s, default)
        lab = await lab(s)
    try:
        report = await asyncio.wait_for(preview(ctx, limit, detailed=True), 60)
    except Exception:
        LOG.warning("Allocator preview failed")
        report = None
    for uid in recipients:
        try:
            await deliver(ctx, uid, report, lab)
        except Exception:
            LOG.warning("Allocator notification pending retry")


async def monitor(ctx, *, preview, lab, default):
    while True:
        try:
            await tick(ctx, preview, lab, default)
        except Exception:
            LOG.exception("Allocator monitoring failed")
        await asyncio.sleep(300)
