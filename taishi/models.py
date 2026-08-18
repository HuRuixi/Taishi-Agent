import re
from datetime import datetime


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def norm_name(name):
    return re.sub(r"\s+", "", str(name or "")).lower()


def new_world(name, premise, direction):
    return {
        "name": name,
        "created_at": now_iso(),
        "premise": premise,
        "direction_default": direction,
        "calendar": {"epoch": "纪元", "eras": []},
        "settings": [],
        "events": [],
        "nations": [],
        "persons": [],
        "families": [],
        "relations": [],
        "prototype_notes": [],
        "tongjian_intro": "",
        "tongjian_sections": {},
        "book_index": {"ce": {}, "zhuan": {}},
        "counters": {"event": 0, "nation": 0, "person": 0, "family": 0, "setting": 0},
        "usage": {"input_tokens": 0, "output_tokens": 0, "calls": 0},
    }


def next_id(world, kind, prefix):
    world["counters"][kind] = world["counters"].get(kind, 0) + 1
    return f"{prefix}_{world['counters'][kind]:04d}"


def find_named(items, name):
    target = norm_name(name)
    if not target:
        return None
    for item in items:
        if norm_name(item.get("name")) == target:
            return item
        for alias in item.get("aliases", []):
            if norm_name(alias) == target:
                return item
    return None


def upsert_named(world, key, prefix, data):
    items = world[key]
    name = data.get("name", "").strip()
    if not name:
        return None, False
    found = find_named(items, name)
    if found is not None:
        for field, value in data.items():
            if field in ("name",):
                continue
            if value in (None, "", [], {}):
                continue
            if field == "aliases":
                merged = list(dict.fromkeys(found.get("aliases", []) + list(value)))
                found["aliases"] = merged
            elif field == "members" and key == "families":
                merged = list(dict.fromkeys(found.get("members", []) + list(value)))
                found["members"] = merged
            elif field == "roles":
                merged = list(dict.fromkeys(found.get("roles", []) + list(value)))
                found["roles"] = merged
            elif isinstance(found.get(field), str) and isinstance(value, str):
                if len(value) >= len(found.get(field) or ""):
                    found[field] = value
            else:
                found[field] = value
        return found, False
    entity = {
        "id": next_id(world, key.rstrip("s"), prefix),
        "name": name,
        "aliases": list(data.get("aliases", [])),
    }
    for field, value in data.items():
        if field not in ("name", "aliases"):
            entity[field] = value
    items.append(entity)
    return entity, True


def upsert_event(world, data):
    title = (data.get("title") or "").strip()
    if not title:
        return None, False
    year = data.get("year")
    try:
        year = int(year)
    except (TypeError, ValueError):
        year = 0
    target = norm_name(title)
    found = None
    for ev in world["events"]:
        if norm_name(ev.get("title")) == target and abs(ev.get("year", 0) - year) <= 1:
            found = ev
            break
    if found is not None:
        for field in ("summary", "location", "certainty"):
            value = data.get(field)
            if value and len(str(value)) >= len(str(found.get(field) or "")):
                found[field] = value
        for field in ("nations", "persons", "families", "tags"):
            value = data.get(field) or []
            found[field] = list(dict.fromkeys(found.get(field, []) + list(value)))
        return found, False
    event = {
        "id": next_id(world, "event", "e"),
        "year": year,
        "year_text": "",
        "title": title,
        "summary": data.get("summary", ""),
        "location": data.get("location", ""),
        "nations": list(data.get("nations", [])),
        "persons": list(data.get("persons", [])),
        "families": list(data.get("families", [])),
        "tags": list(data.get("tags", [])),
        "certainty": data.get("certainty", "史实"),
        "source": data.get("source", ""),
    }
    world["events"].append(event)
    world["events"].sort(key=lambda e: (e.get("year", 0), e.get("id", "")))
    return event, True


def add_relation(world, from_name, to_name, rtype, note=""):
    if not from_name or not to_name or norm_name(from_name) == norm_name(to_name):
        return None, False
    f = norm_name(from_name)
    t = norm_name(to_name)
    for rel in world["relations"]:
        if (
            norm_name(rel.get("from")) == f
            and norm_name(rel.get("to")) == t
            and rel.get("type") == rtype
        ):
            if note and len(note) > len(rel.get("note") or ""):
                rel["note"] = note
            return rel, False
    rel = {"from": from_name, "to": to_name, "type": rtype or "关联", "note": note}
    world["relations"].append(rel)
    return rel, True


def find_event(world, title, year=None, tolerance=2):
    target = norm_name(title)
    if not target:
        return None
    fallback = None
    for ev in world["events"]:
        if norm_name(ev.get("title")) != target:
            continue
        if year is None:
            return ev
        try:
            y = int(year)
        except (TypeError, ValueError):
            return ev
        if abs(ev.get("year", 0) - y) <= tolerance:
            return ev
        fallback = fallback or ev
    return fallback


def era_of_year(world, year):
    for era in world["calendar"].get("eras", []):
        try:
            if int(era.get("start_year", 0)) <= year <= int(era.get("end_year", 0)):
                return era
        except (TypeError, ValueError):
            continue
    return None


def refresh_year_texts(world):
    epoch = world["calendar"].get("epoch", "纪元")
    for ev in world["events"]:
        year = ev.get("year", 0)
        era = era_of_year(world, year)
        if era:
            offset = year - int(era.get("start_year", 0)) + 1
            ev["year_text"] = f"{era['name']}{offset}年"
        elif year >= 1:
            ev["year_text"] = f"{epoch}{year}年"
        else:
            ev["year_text"] = f"{epoch}前{abs(year) + 1}年"


def set_eras(world, eras):
    clean = []
    seen = set()
    for era in eras or []:
        name = (era.get("name") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        try:
            start = int(era.get("start_year", 0))
            end = int(era.get("end_year", 0))
        except (TypeError, ValueError):
            continue
        if end < start:
            start, end = end, start
        clean.append(
            {
                "name": name,
                "start_year": start,
                "end_year": end,
                "theme": era.get("theme", ""),
            }
        )
    clean.sort(key=lambda e: e["start_year"])
    existing = {e["name"]: e for e in world["calendar"].get("eras", [])}
    for era in clean:
        if era["name"] in existing:
            old = existing[era["name"]]
            if len(era.get("theme") or "") > len(old.get("theme") or ""):
                old["theme"] = era["theme"]
            old["start_year"] = min(old["start_year"], era["start_year"])
            old["end_year"] = max(old["end_year"], era["end_year"])
        else:
            world["calendar"].setdefault("eras", []).append(era)
    world["calendar"]["eras"].sort(key=lambda e: e["start_year"])
    refresh_year_texts(world)


def person_event_count(world, name):
    target = norm_name(name)
    return sum(
        1 for ev in world["events"] if any(norm_name(p) == target for p in ev.get("persons", []))
    )


def nation_event_count(world, name):
    target = norm_name(name)
    return sum(
        1 for ev in world["events"] if any(norm_name(n) == target for n in ev.get("nations", []))
    )


def events_of_era(world, era_name):
    era = None
    for e in world["calendar"].get("eras", []):
        if e["name"] == era_name:
            era = e
            break
    if not era:
        return []
    return [
        ev
        for ev in world["events"]
        if int(era["start_year"]) <= ev.get("year", 0) <= int(era["end_year"])
    ]


def events_of_nation(world, nation_name):
    entity = find_named(world["nations"], nation_name)
    names = {norm_name(nation_name)}
    if entity:
        names.add(norm_name(entity["name"]))
        names.update(norm_name(a) for a in entity.get("aliases", []))
    return [
        ev
        for ev in world["events"]
        if any(norm_name(n) in names for n in ev.get("nations", []))
    ]


def events_of_person(world, person_name):
    entity = find_named(world["persons"], person_name)
    names = {norm_name(person_name)}
    if entity:
        names.add(norm_name(entity["name"]))
        names.update(norm_name(a) for a in entity.get("aliases", []))
    return [
        ev
        for ev in world["events"]
        if any(norm_name(p) in names for p in ev.get("persons", []))
    ]


def compact_registry(world):
    return {
        "纪元": [
            f"{e['name']}({e['start_year']}~{e['end_year']})：{e.get('theme','')}"
            for e in world["calendar"].get("eras", [])
        ],
        "国家": [
            f"{n['name']}{'(已亡)' if n.get('status') == 'fallen' else ''}：{n.get('summary','')[:60]}"
            for n in world["nations"]
        ],
        "人物": [
            f"{p['name']}({p.get('nation','') or '无属'})：{p.get('summary','')[:60]}"
            for p in world["persons"]
        ],
        "家族": [f"{f['name']}：{f.get('summary','')[:60]}" for f in world["families"]],
        "关系": [
            f"{r['from']}-{r['type']}-{r['to']}" for r in world["relations"][:80]
        ],
    }
