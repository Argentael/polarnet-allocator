"""Runtime guard for POST /api/payments in MiniShop 3.9.1."""
import asyncio
from pydantic import TypeAdapter, ValidationError

_GIFT = TypeAdapter(bool)
from aiohttp import web


def guard(ctx, catalog, default):
    from .runtime import reserve, enabled, release
    from bot.app.web.webapp.billing_payments import _require_user_id, _json_error, _sale_mode_base

    @web.middleware
    async def preflight(request, handler):
        if request.method != "POST" or request.path != "/api/payments":
            return await handler(request)
        async with ctx.session_factory() as session:
            active = await enabled(session)
        if not active:
            return await handler(request)
        uid = _require_user_id(request)
        try:
            payload = await request.json()
        except ValueError:
            raise web.HTTPBadRequest() from None
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest()
        # Match MiniShop WebAppPaymentCreatePayload.gift coercion.
        try:
            gift = _GIFT.validate_python(payload.get("gift", False))
        except ValidationError:
            raise web.HTTPBadRequest() from None
        mode = _sale_mode_base(str(payload.get("sale_mode") or ""))
        key = str(payload.get("tariff_key") or "").strip()
        cfg = ctx.settings.tariffs_config
        if not cfg or not key or mode not in {"","subscription"} or gift or (
            str(payload.get("method") or "").strip().lower()=="subscription_days"
        ):
            return await handler(request)
        try:
            tariff = cfg.require(key)
        except KeyError:
            return await handler(request)
        ok=True
        if tariff.squad_uuids:
            try:
                ok = await asyncio.wait_for(reserve(ctx,catalog,uid,tariff.squad_uuids,default), 8)
            except Exception:
                return _json_error(503,"allocator_unavailable","Не удалось проверить места. Попробуйте позже.")
            if not ok:
                return _json_error(409,"allocator_full","Свободных мест пока нет. Попробуйте позже.")
        try:
            response=await handler(request)
        except web.HTTPClientError:
            if isinstance(ok,str):
                await release(ctx,uid,ok)
            raise
        if isinstance(ok,str) and 400<=response.status<500:
            await release(ctx,uid,ok)
        return response
    return preflight
