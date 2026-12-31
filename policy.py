def choose(pool, counts, previous, occupied, limit):
    if previous in pool and (occupied or counts.get(previous,0)<limit):
        return previous
    for squad in pool:
        if counts.get(squad,0)<limit:
            return squad
    raise RuntimeError("POLARNET capacity exhausted")
