from . import prompts
from .config import load_config, resolve_model
from .llm import LLMClient, LLMError
from .models import (
    add_relation,
    era_of_year,
    events_of_era,
    events_of_nation,
    events_of_person,
    find_event,
    find_named,
    nation_event_count,
    next_id,
    norm_name,
    person_event_count,
    refresh_year_texts,
    set_eras,
    upsert_event,
    upsert_named,
    now_iso,
)
from .store import WorldStore
from . import websearch


class TaishiEngine:
    def __init__(self, store=None):
        self.store = store or WorldStore()

    def _client(self, task):
        cfg = load_config()
        return LLMClient(
            base_url=cfg.get("base_url", ""),
            api_key=cfg.get("api_key", ""),
            model=resolve_model(cfg, task),
            temperature=cfg.get("temperature", 1.0),
            max_tokens=cfg.get("max_tokens", 8000),
        )

    @staticmethod
    def _record(world, *clients):
        for c in clients:
            for k in ("input_tokens", "output_tokens", "calls"):
                world["usage"][k] = world["usage"].get(k, 0) + c.usage.get(k, 0)

    @staticmethod
    def _noop(_msg):
        pass

    def prototype_research(self, name, query, log=None):
        log = log or self._noop
        with self.store.lock(name):
            world = self.store.load(name)
            cfg = load_config()
            if not cfg.get("web_search", {}).get("enabled", True):
                raise RuntimeError("联网检索已在设置中关闭")
            ws = cfg.get("web_search", {})
            log(f"联网检索原型：{query}")
            try:
                material, results = websearch.gather_material(
                    query,
                    max_results=int(ws.get("max_results", 5)),
                    fetch_pages=int(ws.get("fetch_pages", 3)),
                )
            except RuntimeError as exc:
                log(f"检索失败：{exc}；改用模型自身知识撰写考据。")
                material, results = "（联网检索不可用，请依据通识撰写）", []
            else:
                for r in results:
                    log(f"  来源：{r['title']} — {r['url']}")
            client = self._client("integrate")
            sys_p, user_p, schema = prompts.prototype_research_prompt(query, material)
            note = client.chat_json(sys_p, user_p, schema)
            note["query"] = query
            note["sources"] = [r.get("url", "") for r in results]
            note["created_at"] = now_iso()
            world.setdefault("prototype_notes", []).append(note)
            self._record(world, client)
            self.store.save(name, world)
            log(f"考据完成：{note.get('prototype', query)}")
            return note

    def derive(self, name, direction=None, focus="", log=None):
        log = log or self._noop
        with self.store.lock(name):
            world = self.store.load(name)
            direction = direction or world.get("direction_default", "forward")
            client = self._client("derive")
            render_client = self._client("render")
            dtxt = "倒推（由现世溯往古）" if direction == "backward" else "正推（由起点顺流而下）"
            log(f"开始{dtxt}：「{name}」")

            sys_p, user_p, schema = prompts.era_skeleton_prompt(world, direction, focus)
            data = client.chat_json(sys_p, user_p, schema)
            eras = data.get("eras") or []
            if not eras:
                raise LLMError("纪元骨架为空，推演失败")
            set_eras(world, eras)
            log(f"纪元骨架（{len(eras)}个）：" + "、".join(e["name"] for e in world["calendar"]["eras"]))
            if data.get("notes"):
                log(f"推演思路：{data['notes']}")

            total_new = 0
            for era in world["calendar"]["eras"]:
                existing = events_of_era(world, era["name"])
                if len(existing) >= 3:
                    log(f"纪元「{era['name']}」已有 {len(existing)} 件大事，保留不重推")
                    continue
                log(f"推演「{era['name']}」大事记…")
                sys_p, user_p, schema = prompts.era_events_prompt(world, era, direction, focus)
                ev_data = client.chat_json(sys_p, user_p, schema)
                new_events = []
                for ev in ev_data.get("events", []):
                    ev["source"] = "derive"
                    merged, created = upsert_event(world, ev)
                    if created and merged:
                        new_events.append(merged)
                total_new += len(new_events)
                log(f"  新增大事 {len(new_events)} 件")
                if new_events:
                    sys_p, user_p, schema = prompts.consolidate_prompt(world, new_events)
                    roster = client.chat_json(sys_p, user_p, schema)
                    self._merge_roster(world, roster)
                    log(
                        f"  名录：国+{len(roster.get('nations', []))} "
                        f"人+{len(roster.get('persons', []))} "
                        f"族+{len(roster.get('families', []))}"
                    )
            refresh_year_texts(world)
            self._record(world, client)
            self.store.save(name, world)

            self._render_tongjian(world, render_client, log)
            self._render_top_books(world, render_client, log)
            self._record(world, render_client)
            self.store.save(name, world)
            books = self.store.list_books(name, world)
            log("推演完毕，史书已修撰。")
            return {
                "direction": direction,
                "eras": [e["name"] for e in world["calendar"]["eras"]],
                "new_events": total_new,
                "totals": {
                    "events": len(world["events"]),
                    "nations": len(world["nations"]),
                    "persons": len(world["persons"]),
                    "families": len(world["families"]),
                },
                "books": books,
                "usage": world["usage"],
            }

    def integrate(self, name, content, direction="forward", prototype="", use_web=False, retcon=False, log=None):
        log = log or self._noop
        with self.store.lock(name):
            world = self.store.load(name)
            notes_txt = ""
            if prototype:
                hit = None
                for n in reversed(world.get("prototype_notes", [])):
                    if prototype in (n.get("query", "") + n.get("prototype", "")):
                        hit = n
                        break
                if hit is None and use_web:
                    try:
                        hit = self.prototype_research(name, prototype, log)
                        world = self.store.load(name)
                    except Exception as exc:
                        log(f"原型考据失败：{exc}（继续整合，不带考据）")
                if hit:
                    import json as _json

                    notes_txt = _json.dumps(
                        {k: hit.get(k) for k in ("prototype", "essence", "borrowing", "avoid")},
                        ensure_ascii=False,
                    )

            client = self._client("integrate")
            render_client = self._client("render")
            setting_id = next_id(world, "setting", "s")
            if retcon:
                log("【吃书模式】新设定为绝对正史，矛盾旧史将被改写或焚毁…")
            log("史官整合新设定…")
            sys_p, user_p, schema = prompts.integrate_prompt(
                world, content, direction, notes_txt, retcon=retcon
            )
            delta = client.chat_json(sys_p, user_p, schema)

            affected = self._merge_delta(world, delta, source=setting_id)
            updated_events = self._apply_event_updates(world, delta, log)
            deleted = {"events": [], "entities": []}
            if retcon:
                deleted = self._apply_retcon(world, delta, log)
            world["settings"].append(
                {
                    "id": setting_id,
                    "content": content,
                    "direction": direction,
                    "prototype": prototype,
                    "retcon": retcon,
                    "added_at": now_iso(),
                    "interpretation": delta.get("interpretation", ""),
                    "retcon_notes": list(delta.get("retcon_notes", [])),
                    "deleted": deleted,
                }
            )
            refresh_year_texts(world)
            self._record(world, client)
            self.store.save(name, world)

            books_updated = []
            if retcon:
                self._render_tongjian(world, render_client, log)
                books_updated.append("幻梦通鉴.md")
                books_updated += self._render_existing_books(world, render_client, affected, log)
            else:
                if affected["tongjian_full"]:
                    self._render_tongjian(world, render_client, log)
                    books_updated.append("幻梦通鉴.md")
                elif affected["tongjian_eras"]:
                    self._render_tongjian(
                        world, render_client, log, era_names=sorted(affected["tongjian_eras"])
                    )
                    books_updated.append("幻梦通鉴.md")
                for nation_name in sorted(affected["ce"]):
                    self._render_ce(world, render_client, nation_name, log)
                for target_name in sorted(affected["zhuan"]):
                    self._render_zhuan(world, render_client, target_name, log)
                books_updated += [
                    world["book_index"]["ce"].get(find_named(world["nations"], n)["id"])
                    for n in sorted(affected["ce"])
                    if find_named(world["nations"], n)
                ]
                books_updated += [
                    world["book_index"]["zhuan"].get(t)
                    for t in sorted(affected["zhuan_ids"])
                    if t in world["book_index"]["zhuan"]
                ]
            self._record(world, render_client)
            self.store.save(name, world)
            books_updated = [b for b in dict.fromkeys(books_updated) if b]
            log("整合完毕。")
            return {
                "setting_id": setting_id,
                "retcon": retcon,
                "interpretation": delta.get("interpretation", ""),
                "retcon_notes": delta.get("retcon_notes", []),
                "new_events": affected["new_events"],
                "updated_events": updated_events,
                "deleted": deleted,
                "books_updated": books_updated,
                "usage": world["usage"],
            }

    @staticmethod
    def _event_scope(world, snapshots):
        scope = {"eras": set(), "full": False, "ce": set(), "zhuan": set()}
        for snap in snapshots:
            if not snap:
                continue
            era = era_of_year(world, snap["year"])
            if era:
                scope["eras"].add(era["name"])
            else:
                scope["full"] = True
            scope["ce"].update(snap.get("nations", []))
            scope["zhuan"].update(snap.get("persons", []))
        return scope

    def _render_scope(self, world, client, scope, log):
        updated = []
        try:
            if scope.get("full"):
                self._render_tongjian(world, client, log)
                updated.append("幻梦通鉴.md")
            elif scope.get("eras"):
                self._render_tongjian(
                    world, client, log, era_names=sorted(scope["eras"])
                )
                updated.append("幻梦通鉴.md")
            zhuan_ids = set(world["book_index"]["zhuan"].keys())
            for nm in sorted(scope.get("ce", [])):
                ent = find_named(world["nations"], nm)
                if ent and ent["id"] in world["book_index"]["ce"]:
                    updated.append(self._render_ce(world, client, ent["name"], log))
            for nm in sorted(scope.get("zhuan", [])):
                ent = find_named(world["persons"], nm) or find_named(
                    world["families"], nm
                )
                if ent and ent["id"] in zhuan_ids:
                    updated.append(self._render_zhuan(world, client, ent["name"], log))
        except LLMError as exc:
            log(f"史书重修失败（数据已更正，可稍后重新修撰）：{exc}")
        return [u for u in dict.fromkeys(updated) if u]

    def _render_full_consistency(self, world, client, log):
        updated = []
        try:
            self._render_tongjian(world, client, log)
            updated.append("幻梦通鉴.md")
        except LLMError as exc:
            log(f"通鉴重修失败（数据已更正）：{exc}")
        updated += self._render_existing_books(
            world, client, {"ce": set(), "zhuan": set()}, log
        )
        return [u for u in dict.fromkeys(updated) if u]

    @staticmethod
    def _rewrite_references(world, old_names, new_name, kind):
        field = {"nations": "nations", "persons": "persons", "families": "families"}[kind]
        for ev in world["events"]:
            if ev.get(field):
                ev[field] = [
                    new_name if norm_name(x) in old_names else x for x in ev[field]
                ]
        if kind == "persons":
            for r in world["relations"]:
                if norm_name(r.get("from")) in old_names:
                    r["from"] = new_name
                if norm_name(r.get("to")) in old_names:
                    r["to"] = new_name
            for fam in world["families"]:
                if fam.get("members"):
                    fam["members"] = [
                        new_name if norm_name(m) in old_names else m
                        for m in fam["members"]
                    ]

    def correct_event(self, name, event_id, changes, delete=False, log=None):
        log = log or self._noop
        with self.store.lock(name):
            world = self.store.load(name)
            ev = next((e for e in world["events"] if e["id"] == event_id), None)
            if not ev:
                raise ValueError("事件不存在")
            before = {
                "year": ev["year"],
                "nations": list(ev.get("nations", [])),
                "persons": list(ev.get("persons", [])),
            }
            client = self._client("render")
            snapshots = [before]
            if delete:
                world["events"].remove(ev)
                log(f"勘误：删去事件「{ev['title']}」（{ev.get('year_text') or ev['year']}）")
            else:
                for field in ("title", "summary", "location", "certainty"):
                    value = changes.get(field)
                    if value is not None and str(value) != "":
                        ev[field] = value
                for field in ("nations", "persons", "families", "tags"):
                    value = changes.get(field)
                    if value is not None:
                        ev[field] = [str(x).strip() for x in value if str(x).strip()]
                if changes.get("year") is not None:
                    try:
                        ev["year"] = int(changes["year"])
                    except (TypeError, ValueError):
                        pass
                world["events"].sort(key=lambda e: (e.get("year", 0), e.get("id", "")))
                log(f"勘误：改写事件「{ev['title']}」（{ev.get('year_text') or ev['year']}）")
                snapshots.append(
                    {
                        "year": ev["year"],
                        "nations": list(ev.get("nations", [])),
                        "persons": list(ev.get("persons", [])),
                    }
                )
            refresh_year_texts(world)
            self.store.save(name, world)
            scope = self._event_scope(world, snapshots)
            updated = self._render_scope(world, client, scope, log)
            self._record(world, client)
            self.store.save(name, world)
            return {"books_updated": updated, "usage": world["usage"]}

    ENTITY_TEXT_FIELDS = {
        "nations": ("capital", "summary", "status"),
        "persons": ("nation", "family", "summary", "status"),
        "families": ("origin", "summary"),
    }
    ENTITY_NUM_FIELDS = {
        "nations": ("founded", "dissolved"),
        "persons": ("birth", "death"),
        "families": (),
    }
    ENTITY_LIST_FIELDS = {
        "nations": ("aliases",),
        "persons": ("aliases", "roles"),
        "families": ("aliases", "members"),
    }

    def correct_entity(self, name, kind, entity_id, changes, delete=False, log=None):
        log = log or self._noop
        if kind not in ("nations", "persons", "families"):
            raise ValueError("未知名录类别")
        with self.store.lock(name):
            world = self.store.load(name)
            coll = world[kind]
            ent = next((x for x in coll if x["id"] == entity_id), None)
            if not ent:
                raise ValueError("名录条目不存在")
            store_kind = "ce" if kind == "nations" else "zhuan"
            had_book = ent["id"] in world["book_index"].get(store_kind, {})
            client = self._client("render")
            updated = []
            if delete:
                self._apply_retcon(world, {"entity_deletions": {kind: [ent["name"]]}}, log)
                refresh_year_texts(world)
                self.store.save(name, world)
                updated += self._render_full_consistency(world, client, log)
            else:
                renamed = False
                new_name = (changes.get("name") or "").strip()
                if new_name and norm_name(new_name) != norm_name(ent["name"]):
                    if find_named(coll, new_name):
                        raise ValueError(f"名称「{new_name}」与现有条目冲突")
                    old_name = ent["name"]
                    old_names = {norm_name(old_name)} | {
                        norm_name(a) for a in ent.get("aliases", [])
                    }
                    ent["name"] = new_name
                    self._rewrite_references(world, old_names, new_name, kind)
                    if had_book:
                        old_path = world["book_index"][store_kind].pop(ent["id"], None)
                        if old_path:
                            self.store.remove_book_file(name, old_path)
                    renamed = True
                    log(f"勘误：改「{old_name}」为「{new_name}」，史册随之一新")
                for field in self.ENTITY_TEXT_FIELDS[kind]:
                    value = changes.get(field)
                    if value is not None:
                        ent[field] = value
                for field in self.ENTITY_NUM_FIELDS[kind]:
                    if field in changes:
                        value = changes.get(field)
                        if value in (None, ""):
                            ent[field] = None
                        else:
                            try:
                                ent[field] = int(value)
                            except (TypeError, ValueError):
                                pass
                for field in self.ENTITY_LIST_FIELDS[kind]:
                    value = changes.get(field)
                    if value is not None:
                        ent[field] = [str(x).strip() for x in value if str(x).strip()]
                refresh_year_texts(world)
                self.store.save(name, world)
                if renamed or had_book:
                    try:
                        if kind == "nations":
                            updated.append(self._render_ce(world, client, ent["name"], log))
                        else:
                            updated.append(
                                self._render_zhuan(world, client, ent["name"], log)
                            )
                    except LLMError as exc:
                        log(f"本传重修失败（数据已更正）：{exc}")
                if renamed:
                    updated += self._render_full_consistency(world, client, log)
                else:
                    evs = (
                        events_of_nation(world, ent["name"])
                        if kind == "nations"
                        else events_of_person(world, ent["name"])
                    )
                    eras = set()
                    for e in evs:
                        era = era_of_year(world, e["year"])
                        if era:
                            eras.add(era["name"])
                    try:
                        if eras:
                            self._render_tongjian(
                                world, client, log, era_names=sorted(eras)
                            )
                            updated.append("幻梦通鉴.md")
                    except LLMError as exc:
                        log(f"通鉴重修失败（数据已更正）：{exc}")
            self._record(world, client)
            self.store.save(name, world)
            return {
                "books_updated": [u for u in dict.fromkeys(updated) if u],
                "usage": world["usage"],
            }

    def render_book(self, name, book_key, log=None):
        log = log or self._noop
        with self.store.lock(name):
            world = self.store.load(name)
            client = self._client("render")
            if book_key == "tongjian":
                path = self._render_tongjian(world, client, log)
            elif book_key.startswith("ce:"):
                path = self._render_ce(world, client, book_key[3:], log)
            elif book_key.startswith("zhuan:"):
                path = self._render_zhuan(world, client, book_key[6:], log)
            elif book_key.startswith("jiazhuan:"):
                path = self._render_zhuan(world, client, book_key[9:], log, force_family=True)
            else:
                raise ValueError(f"未知史书: {book_key}")
            self._record(world, client)
            self.store.save(name, world)
            return {"path": path, "usage": world["usage"]}

    def _merge_roster(self, world, roster):
        out = {"ce": set(), "zhuan": set()}
        for n in roster.get("nations", []):
            entity, _ = upsert_named(world, "nations", "n", n)
            if entity:
                out["ce"].add(entity["name"])
        for p in roster.get("persons", []):
            entity, _ = upsert_named(world, "persons", "p", p)
            if entity:
                out["zhuan"].add(entity["name"])
        for f in roster.get("families", []):
            entity, _ = upsert_named(world, "families", "f", f)
            if entity:
                out["zhuan"].add(entity["name"])
        for r in roster.get("relations", []):
            add_relation(world, r.get("from"), r.get("to"), r.get("type"), r.get("note", ""))
        return out

    def _merge_delta(self, world, delta, source=""):
        affected = {
            "tongjian_eras": set(),
            "tongjian_full": False,
            "ce": set(),
            "zhuan": set(),
            "zhuan_ids": set(),
            "new_events": 0,
        }
        roster = self._merge_roster(world, delta)
        affected["ce"] |= roster["ce"]
        affected["zhuan"] |= roster["zhuan"]
        for ev in delta.get("events", []):
            ev["source"] = source or "setting"
            merged, created = upsert_event(world, ev)
            if not merged:
                continue
            if created:
                affected["new_events"] += 1
            era = era_of_year(world, merged.get("year", 0))
            if era:
                affected["tongjian_eras"].add(era["name"])
            else:
                affected["tongjian_full"] = True
            for nm in merged.get("nations", []):
                ent = find_named(world["nations"], nm)
                affected["ce"].add(ent["name"] if ent else nm)
            for nm in merged.get("persons", []):
                ent = find_named(world["persons"], nm)
                affected["zhuan"].add(ent["name"] if ent else nm)
        for nm in affected["zhuan"]:
            ent = find_named(world["persons"], nm) or find_named(world["families"], nm)
            if ent:
                affected["zhuan_ids"].add(ent["id"])
        return affected

    def _apply_event_updates(self, world, delta, log):
        updated = []
        for upd in delta.get("event_updates", []):
            ev = find_event(
                world,
                upd.get("match_title") or upd.get("title"),
                upd.get("match_year", upd.get("year")),
            )
            if not ev:
                continue
            for field in ("title", "summary", "location", "certainty"):
                if upd.get(field):
                    ev[field] = upd[field]
            for field in ("nations", "persons", "families", "tags"):
                if upd.get(field):
                    ev[field] = list(upd[field])
            if upd.get("year") is not None:
                try:
                    ev["year"] = int(upd["year"])
                except (TypeError, ValueError):
                    pass
            updated.append(ev["title"])
        if updated:
            world["events"].sort(key=lambda e: (e.get("year", 0), e.get("id", "")))
            log(f"改写旧事件 {len(updated)} 件：" + "、".join(updated[:6]))
        return updated

    def _apply_retcon(self, world, delta, log):
        deleted = {"events": [], "entities": []}
        for d in delta.get("event_deletions", []):
            ev = find_event(world, d.get("title"), d.get("year"))
            if ev:
                world["events"].remove(ev)
                deleted["events"].append(ev["title"])
                log(f"吃书：删去旧事件「{ev['title']}」")
        ent_del = delta.get("entity_deletions") or {}
        for key, store_kind in (("nations", "ce"), ("persons", "zhuan"), ("families", "zhuan")):
            for nm in ent_del.get(key, []):
                ent = find_named(world[key], nm)
                if not ent:
                    continue
                world[key].remove(ent)
                names = {norm_name(ent["name"])} | {
                    norm_name(a) for a in ent.get("aliases", [])
                }
                for ev in world["events"]:
                    for field in ("nations", "persons", "families"):
                        if ev.get(field):
                            ev[field] = [
                                x for x in ev[field] if norm_name(x) not in names
                            ]
                world["relations"] = [
                    r
                    for r in world["relations"]
                    if norm_name(r.get("from")) not in names
                    and norm_name(r.get("to")) not in names
                ]
                if key == "persons":
                    for fam in world["families"]:
                        if fam.get("members"):
                            fam["members"] = [
                                m for m in fam["members"] if norm_name(m) not in names
                            ]
                path = world["book_index"].get(store_kind, {}).pop(ent["id"], None)
                if path:
                    self.store.remove_book_file(world["name"], path)
                    log(f"吃书：除名「{ent['name']}」，并焚其卷（{path}）")
                else:
                    log(f"吃书：除名「{ent['name']}」")
                deleted["entities"].append(ent["name"])
        return deleted

    def _render_existing_books(self, world, client, affected, log):
        updated = []
        ce_targets = set(affected.get("ce", []))
        nation_by_id = {n["id"]: n["name"] for n in world["nations"]}
        for nid in world["book_index"]["ce"]:
            if nid in nation_by_id:
                ce_targets.add(nation_by_id[nid])
        zhuan_targets = set(affected.get("zhuan", []))
        target_by_id = {p["id"]: p["name"] for p in world["persons"]}
        target_by_id.update({f["id"]: f["name"] for f in world["families"]})
        for tid in world["book_index"]["zhuan"]:
            if tid in target_by_id:
                zhuan_targets.add(target_by_id[tid])
        for nm in sorted(ce_targets):
            try:
                updated.append(self._render_ce(world, client, nm, log))
            except (LLMError, ValueError) as exc:
                log(f"《{nm}策》修撰失败：{exc}")
        for nm in sorted(zhuan_targets):
            try:
                updated.append(self._render_zhuan(world, client, nm, log))
            except (LLMError, ValueError) as exc:
                log(f"《{nm}传》修撰失败：{exc}")
        return [u for u in updated if u]

    def _render_tongjian(self, world, client, log, era_names=None):
        eras = world["calendar"].get("eras", [])
        if not eras and world["events"]:
            years = [ev.get("year", 0) for ev in world["events"]]
            eras = [
                {
                    "name": "编年",
                    "start_year": min(years),
                    "end_year": max(years),
                    "theme": "草创纪事",
                }
            ]
            world["calendar"]["eras"] = eras
            refresh_year_texts(world)
        if not eras:
            log("尚无纪元，幻梦通鉴暂缓修撰")
            return None
        if not world.get("tongjian_intro") or era_names is None:
            log("撰《幻梦通鉴》总序…")
            sys_p, user_p, _ = prompts.render_tongjian_intro_prompt(world)
            world["tongjian_intro"] = client.chat(sys_p, user_p).strip()
        sections = world.setdefault("tongjian_sections", {})
        targets = list(era_names) if era_names else [e["name"] for e in eras]
        for ename in targets:
            era = next((e for e in eras if e["name"] == ename), None)
            if not era:
                continue
            evs = events_of_era(world, ename)
            if not evs:
                if sections.pop(ename, None) is not None:
                    log(f"「{ename}」已无大事，其卷撤下")
                continue
            log(f"修撰《幻梦通鉴·{ename}》卷…（素材 {len(evs)} 条）")
            sys_p, user_p, _ = prompts.render_tongjian_section_prompt(world, era, evs)
            sections[ename] = client.chat(sys_p, user_p).strip()
        lines = [
            f"# 幻梦通鉴 · {world['name']}",
            "",
            "> 太史Agent 撰 · 全局世界编年史",
            "",
            world.get("tongjian_intro", ""),
            "",
        ]
        covered = set()
        for era in eras:
            text = sections.get(era["name"])
            if not text:
                continue
            lines.append(f"## {era['name']}（{era['start_year']} ~ {era['end_year']} 年）")
            lines.append("")
            lines.append(text)
            lines.append("")
            for ev in events_of_era(world, era["name"]):
                covered.add(ev["id"])
        rest = [ev for ev in world["events"] if ev["id"] not in covered]
        if rest:
            lines.append("## 编外纪事")
            lines.append("")
            for ev in rest:
                lines.append(f"- 〔{ev.get('year_text') or ev['year']}〕**{ev['title']}**：{ev.get('summary', '')}")
            lines.append("")
        content = "\n".join(lines)
        self.store.write_book(world["name"], "幻梦通鉴.md", content)
        log("《幻梦通鉴》已更新")
        return "幻梦通鉴.md"

    def _render_ce(self, world, client, nation_name, log):
        nation = find_named(world["nations"], nation_name)
        if not nation:
            raise ValueError(f"未找到国家：{nation_name}")
        evs = events_of_nation(world, nation["name"])
        log(f"修撰《蜃楼策·{nation['name']}策》…（素材 {len(evs)} 条）")
        sys_p, user_p, _ = prompts.render_ce_prompt(world, nation, evs, world["persons"])
        body = client.chat(sys_p, user_p).strip()
        content = (
            f"# 蜃楼策 · {nation['name']}策\n\n> 太史Agent 撰 · 国别史\n\n{body}\n"
        )
        path = self.store.book_rel("ce", nation["name"])
        self.store.write_book(world["name"], path, content)
        world["book_index"]["ce"][nation["id"]] = path
        log(f"《{nation['name']}策》已更新")
        return path

    def _render_zhuan(self, world, client, target_name, log, force_family=False):
        person = None if force_family else find_named(world["persons"], target_name)
        family = find_named(world["families"], target_name) if person is None else None
        if person is None and family is None:
            raise ValueError(f"未找到人物或家族：{target_name}")
        if person is not None:
            target, kind = person, "person"
            evs = events_of_person(world, person["name"])
            rels = [
                r
                for r in world["relations"]
                if norm_name(r["from"]) == norm_name(person["name"])
                or norm_name(r["to"]) == norm_name(person["name"])
            ]
            label = f"{person['name']}传"
        else:
            target, kind = family, "family"
            evs = []
            seen = set()
            names = list(family.get("members", [])) + [family["name"]]
            for nm in names:
                for ev in events_of_person(world, nm):
                    if ev["id"] not in seen:
                        seen.add(ev["id"])
                        evs.append(ev)
            for ev in world["events"]:
                if any(norm_name(x) == norm_name(family["name"]) for x in ev.get("families", [])):
                    if ev["id"] not in seen:
                        seen.add(ev["id"])
                        evs.append(ev)
            evs.sort(key=lambda e: e.get("year", 0))
            member_set = {norm_name(m) for m in family.get("members", [])}
            rels = [
                r
                for r in world["relations"]
                if norm_name(r["from"]) in member_set or norm_name(r["to"]) in member_set
            ]
            label = f"{family['name']}家传"
        log(f"修撰《黄粱传·{label}》…（素材 {len(evs)} 条）")
        sys_p, user_p, _ = prompts.render_zhuan_prompt(world, target, kind, evs, rels)
        body = client.chat(sys_p, user_p).strip()
        content = f"# 黄粱传 · {label}\n\n> 太史Agent 撰 · 纪传体史书\n\n{body}\n"
        path = self.store.book_rel("jiazhuan" if kind == "family" else "zhuan", target["name"])
        self.store.write_book(world["name"], path, content)
        world["book_index"]["zhuan"][target["id"]] = path
        log(f"《{label}》已更新")
        return path

    def _render_top_books(self, world, client, log, max_nations=10, max_persons=8, max_families=3):
        nations = sorted(
            world["nations"], key=lambda n: nation_event_count(world, n["name"]), reverse=True
        )[:max_nations]
        for n in nations:
            if nation_event_count(world, n["name"]) == 0:
                continue
            try:
                self._render_ce(world, client, n["name"], log)
            except (LLMError, ValueError) as exc:
                log(f"《{n['name']}策》修撰失败：{exc}")
        persons = sorted(
            world["persons"], key=lambda p: person_event_count(world, p["name"]), reverse=True
        )[:max_persons]
        for p in persons:
            if person_event_count(world, p["name"]) == 0:
                continue
            try:
                self._render_zhuan(world, client, p["name"], log)
            except (LLMError, ValueError) as exc:
                log(f"《{p['name']}传》修撰失败：{exc}")
        for f in world["families"][:max_families]:
            try:
                self._render_zhuan(world, client, f["name"], log)
            except (LLMError, ValueError) as exc:
                log(f"《{f['name']}家传》修撰失败：{exc}")
