"""Private Telegram dashboard. Only explicit alert actions change preferences."""
import asyncio
import logging
from html import escape

from aiogram import F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

PAGE = 6
LOG = logging.getLogger(__name__)


def dashboard(data, limit, override, page, lab, alerts, settings=False):
    mode = "🟢 Распределение · запись включена" if lab else "🟣 Симуляция · без назначений"
    lines = ["🐻 <b>POLARNET · Allocator</b>", mode]
    suffix = f":{override}:{page}"
    buttons = []

    def button(label, action, tail=suffix):
        return InlineKeyboardButton(text=label, callback_data="pna:"+action+tail)

    alert_label = "🔔 Уведомления включены" if alerts else "🔕 Уведомления выключены"
    if settings:
        lines += ["", "<b>Настройки</b>", f"Лимит на сквад · {limit}", alert_label,
                  "", "Проверка каждые 5 минут. Пороги загрузки — 80%, 95% и 100%.",
                  "", "Изменить лимит можно в MiniShop → Плагины → POLARNET Allocator → Настройки.",
                  "Разовый лимит — <code>/allocator 50</code>. Прогноз для 100 новых клиентов — <code>/allocator plan 100</code>."]
        buttons.append([button("🔕 Выключить уведомления" if alerts else "🔔 Включить уведомления",
                               "off" if alerts else "on")])
        buttons.append([button("‹ К отчёту", "show")])
    else:
        rows = data["rows"]
        pages = max(1, (len(rows)+PAGE-1)//PAGE)
        page = min(page, pages-1)
        if override:
            lines += ["", f"Разовый прогноз · {override} мест на сквад", f"Сохранённый лимит · {limit}"]
        if len(rows)>1:
            active = sum(r["active"] for r in rows)
            held = sum(r["reserved"] for r in rows)
            lines += ["", f"<b>Всего сквадов · {len(rows)}</b>",
                      f'Активных {active} · Резерв {held} · Свободно {data["free"]}']
        for r in rows[page*PAGE:(page+1)*PAGE]:
            used = r["active"] + r["reserved"]
            pct = min(100,used*100//r["limit"])
            excess = max(0,used-r["limit"])
            blocks = min(10, pct//10)
            status = {"offline":"⚫","full":"🔴","critical":"🟠","warning":"🟡","ok":"🟢"}[r["state"]]
            lines += ["", f'{status} <b>{escape(r["name"])}</b>',
                      f'<code>{"▰"*blocks}{"▱"*(10-blocks)}</code>  {pct}% · {used}/{r["limit"]}',
                      f'Активных {r["active"]} · Резерв {r["reserved"]} · Свободно {r["free"]}']
            if excess:
                lines.append(f"Превышение на {excess}")
            if r["state"]=="offline":
                lines.append(escape(r.get("reason") or "Сквад недоступен"))
        lines += ["", ("🎯 Следующий сквад\n<code>"+escape(data["next"])+"</code>"
                       if data["next"] else "🔴 <b>Нет доступных мест</b>"), "", alert_label]
        if pages>1:
            lines.append(f"Страница {page+1} из {pages}")
            buttons.append([button(label,"show",f":{override}:{i}") for label,i in
                            [("‹ Назад",page-1),("Далее ›",page+1)] if 0<=i<pages])
        buttons.append([button("↻ Обновить","show"), button("⚙️ Настройки","prefs")])
        buttons.append([button("🔕 Выключить уведомления" if alerts else "🔔 Включить уведомления",
                               "disable" if alerts else "enable")])
        if override:
            buttons.append([button("К текущему лимиту","show",":0:0")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)


def plan_text(data, count, limit):
    left = count
    chunks = []
    for row in data["rows"]:
        if row["state"]=="offline":
            continue
        take = min(left, max(0, limit-row["active"]-row["reserved"]))
        if take:
            start = count-left+1
            left -= take
            span = str(start) if take==1 else f"{start}–{count-left}"
            chunks.append(f'{span} → <code>{escape(row["name"])}</code> · +{take}')
    lines = ["<b>Прогноз для новых клиентов</b>",f"Заявок {count} · Лимит {limit}",""]
    lines.extend(chunks[:24])
    if len(chunks)>24:
        lines.append(f"Ещё сквадов в расчёте — {len(chunks)-24}")
    lines += ["",f"Получат место · {count-left}",f"Без места · {left}",
              "Разовый расчёт без записи и резервирования."]
    return "\n".join(lines)


def attach(router, ctx, preview, capacity, default, lab):
    from .monitor import authorized, subscribe, subscribed
    lock = asyncio.Lock()

    async def run(message, uid, action, override=0, page=0, edit=False):
        if lock.locked():
            return await message.answer("Проверка уже идёт. Повторите через несколько секунд.")
        async with lock:
            try:
                async with ctx.session_factory() as session:
                    if not await authorized(session, uid):
                        return
                    limit = await capacity(session, default)
                    alerts = await subscribed(session, uid)
                    live = await lab(session) if callable(lab) else lab
                if action=="import":
                    result = await asyncio.wait_for(preview(ctx, limit, True), 20)
                    return await message.answer(result, parse_mode=None)
                if action in ("on","off","enable","disable"):
                    alerts = action in ("on","enable")
                    await subscribe(ctx, uid, alerts)
                prefs = action in ("prefs","on","off")
                data = None if prefs else await asyncio.wait_for(
                    preview(ctx, override or limit, detailed=True), 20)
                if action=="plan":
                    return await message.answer(plan_text(data,page,override or limit),parse_mode="HTML")
                body, markup = dashboard(data, limit, override, page, live, alerts, prefs)
                send = message.edit_text if edit else message.answer
                await send(body, reply_markup=markup, parse_mode="HTML")
            except TelegramBadRequest as exc:
                if "message is not modified" not in str(exc):
                    await message.answer("Откройте свежий отчёт командой /allocator.")
            except PermissionError:
                return
            except Exception:
                LOG.exception("Allocator dashboard request failed")
                await message.answer("Не удалось завершить запрос. Проверьте /allocator settings и доступ к панели.")

    async def command(message):
        if message.chat.type!="private" or message.chat.id!=message.from_user.id:
            return
        args = message.text.split()[1:]
        actions = {(): "show", ("settings",):"prefs", ("alerts","on"):"on",
                   ("alerts","off"):"off", ("import","confirm"):"import"}
        if len(args) in (2,3) and args[0]=="plan" and all(
            0<len(n)<=6 and n.isdecimal() and 1<=int(n)<=100000 for n in args[1:]):
            await run(message,message.from_user.id,"plan",int(args[2]) if len(args)==3 else 0,int(args[1]))
        elif tuple(args) in actions:
            await run(message, message.from_user.id, actions[tuple(args)])
        elif len(args)==1 and len(args[0])<=6 and args[0].isdecimal() and 1<=int(args[0])<=100000:
            await run(message, message.from_user.id, "show", int(args[0]))
        else:
            await message.answer("Пример разового прогноза — /allocator 50. Лимит от 1 до 100000.")

    async def callback(query):
        msg = query.message
        if not msg or msg.chat.type!="private" or msg.chat.id!=query.from_user.id:
            return await query.answer()
        _, action, override, page = query.data.split(":")
        if int(override)>100000:
            return await query.answer()
        await query.answer("Обновляю…" if action=="show" else None)
        await run(msg, query.from_user.id, action, int(override), int(page), True)

    router.message.register(command, Command("allocator"))
    router.callback_query.register(callback, F.data.regexp(
        r"^pna:(show|prefs|enable|disable|on|off):[0-9]{1,6}:[0-9]{1,6}$"))
