"""Read-only selection of numbered customer squads. No network or database access."""
import re
from uuid import UUID

def discover(rows):
    if not isinstance(rows, (list, tuple)):
        raise ValueError("Squad list unavailable")
    ordered = {}
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            raise ValueError("Invalid squad record")
        match = re.fullmatch(r"ACCESS-CUSTOMERS-([0-9]{2,})", row["name"])
        if not match:
            continue
        number = int(match[1])
        uid = str(UUID(str(row.get("uuid"))))
        if not number or number in ordered or uid in seen:
            raise ValueError("Zero or duplicate squad number, or duplicate UUID")
        seen.add(uid)
        ordered[number] = uid
    return tuple(ordered[k] for k in sorted(ordered))

import asyncio
import time

class Catalog:
    def __init__(self, panel):
        self.panel = panel
        self.lock = asyncio.Lock()
        self.until = 0

    async def read(self):
        async with self.lock:
            if time.monotonic() < self.until:
                return self.snapshot
            rows = await self.panel.get_internal_squads(fresh=True)
            pool = discover(rows)
            self.names = {str(UUID(str(r["uuid"]))): r["name"] for r in rows if str(r.get("uuid")).lower() in pool}
            ready = []
            diagnostics = {}
            owners = {}
            for uid in pool:
                item = next(r for r in rows if str(r.get("uuid")).lower() == uid)
                if "inbounds" not in item:
                    item = await self.panel.get_internal_squad(uid)
                if not isinstance(item, dict) or not isinstance(item.get("inbounds"), list):
                    raise RuntimeError("Unknown inbounds format")
                inbound_count = len(item["inbounds"])
                nodes = await self.panel.get_internal_squad_accessible_nodes(uid) if inbound_count else None
                if not inbound_count:
                    reason = "Нет входящих подключений"
                elif not isinstance(nodes, list):
                    reason = "Панель не вернула список нод"
                elif not nodes:
                    reason = "Нет доступных нод"
                else:
                    reason = None
                    ready.append(uid)
                diagnostics[uid] = dict(inbounds=inbound_count,
                    nodes=len(nodes) if isinstance(nodes,list) else None, reason=reason, shared=[])
                for node in nodes if isinstance(nodes,list) else ():
                    if isinstance(node,dict):
                        key=node.get("uuid") or node.get("nodeUuid")
                        if isinstance(key,str) and key.strip():
                            owners.setdefault(key.lower(),set()).add(uid)
            peers = {uid:set() for uid in pool}
            for members in owners.values():
                for uid in members:
                    peers[uid].update(members-{uid})
            for uid in pool:
                diagnostics[uid]["shared"] = sorted(self.names[q] for q in peers[uid])
            self.diagnostics = diagnostics
            self.snapshot = pool, tuple(ready)
            self.until = time.monotonic() + 60
            return self.snapshot

def forecast(ready, counts, limit):
    return next((q for q in ready if counts.get(q,0)<limit),None)
