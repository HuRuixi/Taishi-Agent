STYLE_GUIDE = """【文风要求】
1. 文白相间，有太史公笔法：叙事简洁冷峻，议论处可感慨，但不堆砌辞藻。
2. 多写具体的人、事、物、地名、数字，少写抽象概念；小孩子也能读懂发生了什么。
3. 避免 AI 腔：不用「不是……而是……」的对照句式，不用「在这个……的世界里」开头，不滥用「见证」「诉说」「烙印」等词。
4. 避免套路化设定：除非用户设定如此，不写晶石、雾海、灯塔、血脉诅咒、失落帝国、天选之子等陈词。
5. 一切专有名词与既有上下文保持一致，禁止改名。"""

ANTI_HALLUCINATION = """【一致性铁律】
1. 上下文中给出的设定、纪元、国名、人名、事件优先于你自身的任何知识；冲突时以上下文为准。
2. 不得与已有事件矛盾；如需修正旧设定，必须在 retcon_notes 中显式说明，不得在叙事中悄悄改口。
3. 你只使用上下文中的专有名词；新造名词（新国、新人）只有在设定或推演确有需要时才允许，且一经创造即入正史。"""

SCHEMA_ERAS = """{
  "eras": [
    {"name": "纪元名", "start_year": 1, "end_year": 120, "theme": "该纪元的主线一句话"}
  ],
  "notes": "整体推演思路，100字以内"
}"""

SCHEMA_EVENTS = """{
  "events": [
    {
      "year": 15,
      "title": "事件名（不超过15字）",
      "summary": "事件始末，60~150字，含起因经过结果",
      "location": "发生地",
      "nations": ["涉及国名"],
      "persons": ["涉及人名"],
      "families": ["涉及家族名，可空"],
      "tags": ["战争/政变/外交/灾异/文化/经济/技术/宗教 等"],
      "certainty": "史实 或 推测 或 传说"
    }
  ]
}"""

SCHEMA_CONSOLIDATE = """{
  "nations": [
    {"name": "国名", "aliases": ["别称"], "founded": 1, "dissolved": null, "capital": "都城", "summary": "国情一句话", "status": "active 或 fallen"}
  ],
  "persons": [
    {"name": "人名", "aliases": ["字/号/绰号"], "birth": 1, "death": null, "nation": "所属国名或空", "family": "所属家族或空", "roles": ["身份如 君主/将领/谋臣/商人"], "summary": "生平一句话", "status": "alive 或 dead 或 legendary"}
  ],
  "families": [
    {"name": "家族名", "origin": "发源地", "summary": "家族一句话", "members": ["成员人名"]}
  ],
  "relations": [
    {"from": "人名甲", "to": "人名乙", "type": "君臣/父子/兄弟/配偶/仇敌/盟友/师生/同僚", "note": "关系说明一句话"}
  ]
}"""

SCHEMA_INTEGRATE = """{
  "events": [同事件结构],
  "event_updates": [
    {"match_title": "要改写的旧事件标题", "match_year": 其年份, "title": "新标题", "year": 新年份, "summary": "新始末", "location": "", "nations": [], "persons": [], "families": [], "tags": [], "certainty": "史实"}
  ],
  "event_deletions": [{"title": "应删除的旧事件标题", "year": 其年份}],
  "nations": [同国家结构],
  "persons": [同人物结构],
  "families": [同家族结构],
  "relations": [同关系结构],
  "entity_deletions": {"nations": ["应除名的国名"], "persons": ["应除名的人名"], "families": ["应除名的家族名"]},
  "retcon_notes": ["对既有设定的修正说明，无则空数组"],
  "interpretation": "本条设定如何融入既有体系，80字以内"
}"""

SCHEMA_PROTOTYPE = """{
  "prototype": "原型名",
  "essence": "该原型与推演最相关的历史肌理：制度、兴亡节奏、关键转折、地缘逻辑，300字以内",
  "borrowing": ["可借鉴的具体模式，每条一句话，3~6条"],
  "avoid": ["照搬会失真、应当改造的点，每条一句话，1~3条"]
}"""


def _fmt_world_brief(world):
    import json as _json
    from .models import compact_registry

    reg = compact_registry(world)
    lines = [f"世界观名：{world['name']}", f"世界底座（初始设定）：{world.get('premise', '')}"]
    for key, items in reg.items():
        if items:
            lines.append(f"{key}：")
            lines.extend(f"  - {s}" for s in items[:60])
    notes = world.get("prototype_notes") or []
    if notes:
        lines.append("原型考据笔记：")
        for n in notes[-3:]:
            lines.append(f"  - {_json.dumps(n, ensure_ascii=False)[:400]}")
    return "\n".join(lines)


def _fmt_events(events, limit=None):
    events = list(events)
    if limit:
        events = events[-limit:]
    lines = []
    for ev in events:
        who = "、".join(ev.get("persons", [])[:4])
        where = f"@{ev.get('location')}" if ev.get("location") else ""
        lines.append(
            f"  [{ev.get('year_text') or ev.get('year')}] {ev.get('title')}{where}"
            f"（{who}）：{(ev.get('summary') or '')[:80]}"
        )
    return "\n".join(lines) if lines else "  （尚无事件）"


def era_skeleton_prompt(world, direction, focus=""):
    system = (
        "你是太史令，执掌虚构世界的编年架构。你只负责搭建纪元骨架，"
        "不负责写具体事件，不负责写散文。"
    )
    if direction == "backward":
        task = (
            "用户给出的世界底座描述的是【现世状态】。你的任务是倒推："
            "从现世出发，向过去推演它是如何一步步形成的，"
            "划分出从远古到现世的完整纪元序列（按时间正序排列，最古的在前）。\n"
            "越古老的时代可以越模糊、越带传说色彩；纪元的划分要体现因果关系："
            "每个纪元的主题应当能解释下一个纪元为何到来。"
        )
    else:
        task = (
            "用户给出的世界底座描述的是【世界的起点或前提】。你的任务是正推："
            "从起点出发，推演世界此后数百年的历史走向，"
            "划分出从开端到现世的完整纪元序列（按时间正序排列）。\n"
            "纪元划分要体现兴亡节奏：崛起、鼎盛、衰乱、重组，环环相扣。"
        )
    existing = world["calendar"].get("eras", [])
    existing_txt = ""
    if existing:
        existing_txt = (
            "\n【已有纪元（必须保留并衔接，可在其前/后/间隙增补）】\n"
            + "\n".join(
                f"  - {e['name']}({e['start_year']}~{e['end_year']})：{e.get('theme','')}"
                for e in existing
            )
        )
    user = f"""【世界资料】
{_fmt_world_brief(world)}
{existing_txt}
【任务】{task}
{f'【侧重】{focus}' if focus else ''}
【规则】
1. 纪元总数 4~8 个（含已有纪元），每个纪元 30~200 年，首尾相接，覆盖从开端到现世的完整时间轴。
2. 纪元名要有史书气味（如「群雄纪」「南渡纪」），不用「第一纪元」这类流水名。
3. start_year 从 1 开始（纪元元年）；若需表现传说时代，允许从负数开始。
4. 只输出 JSON。"""
    return system, user, SCHEMA_ERAS


def era_events_prompt(world, era, direction, focus=""):
    system = (
        "你是太史令，为虚构世界的一个纪元撰写编年大事记。"
        "你只负责产出结构化的大事条目，不写散文，不评价。"
    )
    if direction == "backward":
        task = (
            "本纪元的史实是【倒推】出来的：它们要解释后世局面何以形成。"
            "久远之事标「传说」，有间接依据的标「推测」，直接承袭设定的标「史实」。"
        )
    else:
        task = "本纪元的史实从既有设定顺势正推而出，承前启后，合乎因果。"
    user = f"""【世界资料】
{_fmt_world_brief(world)}
【本纪元】{era['name']}（{era['start_year']}~{era['end_year']}年）
主题：{era.get('theme', '')}
【世界既有大事（保持衔接，不得矛盾）】
{_fmt_events(world['events'], 25)}
【任务】为本纪元推演 8~16 件大事。{task}
{f'【侧重】{focus}' if focus else ''}
【规则】
1. 事件年份必须落在本纪元范围内，按时间正序排列。
2. 大事要有类型分布：战争、政变、外交、灾异、经济、文化，不要全是打仗。
3. 事件之间要有因果链：前事之果为后事之因；至少有两条跨事件的长线（如一个家族的兴起、一场旷日持久的对抗）。
4. 涉及的国家、人物尽量沿用【世界资料】中已有的名字；确需新造时给出可入史的名字，不用「某将军」「一个商人」。
5. 每件大事的 summary 写清起因、经过、结果，指明谁做了什么。
6. 只输出 JSON。"""
    return system, user, SCHEMA_EVENTS


def consolidate_prompt(world, new_events):
    system = (
        "你是太史令属下的户籍与谱牒官。你只负责从大事记中整理"
        "国家、人物、家族、关系的名录，不写叙事，不发明史实。"
    )
    user = f"""【世界资料（已有名录，优先归并到这些条目）】
{_fmt_world_brief(world)}
【新增大事记】
{_fmt_events(new_events)}
【任务】从上述大事记中提取并整理名录：涉及的国家、人物、家族，以及人物之间的关系。
【规则】
1. 已有名录中出现的名字，原样使用其 name，把新信息补进 summary 等字段；不要造重复条目。
2. 同一人物的别称（字、号、绰号）并入 aliases，不要当成两个人。
3. birth/death/founded/dissolved 只在有据时填写，无据填 null；status 依其结局判断。
4. relations 只收录大事记中确有体现的关系；from/to 用人名。
5. 只输出 JSON，没有的类别给空数组。"""
    return system, user, SCHEMA_CONSOLIDATE


def integrate_prompt(world, setting_content, direction, prototype_notes="", retcon=False):
    system = (
        "你是太史令，负责把一条新设定融入已经写就的世界史册。"
        "你只做结构化整合：把新设定翻译为事件、名录与关系的增删改，不写散文。"
    )
    hint = (
        "本条设定描述的是世界的【现世/果】，请以倒推方式补足它的来龙去脉。"
        if direction == "backward"
        else "本条设定描述的是世界的【前提/因】，请以正推方式延展它引发的后果。"
    )
    if retcon:
        mode = """【吃书模式（最高优先级）】新设定是绝对正史，与之矛盾的旧史一律让路：
1. 与新设定直接矛盾的旧事件：能改写的列入 event_updates（match_title 必须与旧事件标题一致），无法调和的列入 event_deletions。
2. 与新设定直接矛盾的旧国家/人物/家族：列入 entity_deletions 除名，其史书将被焚毁；其残留于其他事件中的名字也会被抹去。
3. 删除须有分寸：只删直接矛盾者；受牵连但本身不矛盾的旧史，予以保留。
4. retcon_notes 中逐条说明：删改了什么、为何删改。"""
    else:
        mode = """【调和模式】旧史主干不动，新设定须委曲融入：
1. event_deletions 与 entity_deletions 必须为空。
2. event_updates 仅用于在不改变旧事件结论的前提下补充细节；无需要则给空数组。
3. 新旧冲突时保留旧设定，在 retcon_notes 中说明如何调和。"""
    user = f"""【世界资料】
{_fmt_world_brief(world)}
【近年大事（节录）】
{_fmt_events(world['events'], 20)}
【新设定（原文）】
{setting_content}
{f'【原型考据（联网检索所得，供参考肌理，不得照抄专名）】{prototype_notes}' if prototype_notes else ''}
【任务】把新设定融入上述既有体系。{hint}
{mode}
【规则】
1. 新设定中提到的专名若与【世界资料】中已有者相同或近似，一律归并到已有条目，不得另立。
2. 由新设定派生出的历史事件写入 events（0~10件），年份落在合适的纪元内；推断出来的标「推测」。
3. 新设定直接陈述的事实标「史实」。
4. 涉及的国家、人物、家族、关系分别写入对应数组，规则同前。
5. interpretation 用80字以内说明本次融入的思路。
6. 只输出 JSON。"""
    return system, user, SCHEMA_INTEGRATE


def prototype_research_prompt(query, material):
    system = "你是考据官，负责把联网检索到的真实历史资料提炼为可供虚构世界借鉴的肌理笔记。"
    user = f"""【检索主题】{query}
【检索到的资料（可能有噪声）】
{material}
【任务】提炼该原型最值得借鉴的历史肌理。
【规则】
1. 只依据所给资料与通识，不编造具体年代数字；资料矛盾时取主流说法。
2. essence 聚焦制度、地缘、兴亡节奏、关键转折，不写人物八卦。
3. borrowing 给出可以直接化用的模式；avoid 指出照搬会失真的地方。
4. 只输出 JSON。"""
    return system, user, SCHEMA_PROTOTYPE


def render_tongjian_intro_prompt(world):
    system = "你是太史令，为一部世界编年史撰写卷首总序。"
    user = f"""【世界资料】
{_fmt_world_brief(world)}
【任务】为《幻梦通鉴·{world['name']}》撰写总序，200~350字。
【要求】
1. 仿史家序例：交代此书所记何世、起于何年、讫于何年、因何而作。
2. {STYLE_GUIDE}
3. 只输出序文本身，不要标题，不要 JSON。"""
    return system, user, None


def render_tongjian_section_prompt(world, era, events):
    system = "你是太史令，撰写世界编年史中一个纪元的正文。"
    user = f"""【世界资料】
{_fmt_world_brief(world)}
【本纪元】{era['name']}（{era['start_year']}~{era['end_year']}年）主题：{era.get('theme','')}
【本纪元大事记（素材，必须全数编入）】
{_fmt_events(events)}
【任务】撰写《幻梦通鉴》{era['name']}卷正文。
【要求】
1. 编年体：以「〔年份〕」起头逐条系事，数年无事可合叙；大事记中的每件事都要写到，可补充因果过渡，但不得新造大事。
2. 卷首用一两句话总提本纪元形势；卷末可用「太史曰」式短评收束（不超过80字）。
3. 涉及的人名、国名与【世界资料】完全一致。
4. 总量 400~900 字。
5. {STYLE_GUIDE}
6. 只输出正文，不要输出卷名标题，不要 JSON。"""
    return system, user, None


def render_ce_prompt(world, nation, events, rulers_persons):
    system = "你是太史令，撰写国别史。"
    related = [
        p for p in world["persons"] if (p.get("nation") or "") == nation["name"]
    ][:20]
    persons_txt = "\n".join(
        f"  - {p['name']}（{'/'.join(p.get('roles', [])[:3]) or '身份不详'}，"
        f"{p.get('birth','?')}~{p.get('death') or '今'}）：{(p.get('summary') or '')[:60]}"
        for p in related
    ) or "  （无）"
    user = f"""【世界资料】
{_fmt_world_brief(world)}
【本国】{nation['name']}（别称：{'、'.join(nation.get('aliases', [])) or '无'}）
起讫：{nation.get('founded') or '传说'} ~ {nation.get('dissolved') or '今'}；都城：{nation.get('capital') or '不详'}；现状：{'已亡' if nation.get('status') == 'fallen' else '存续'}
国情：{nation.get('summary', '')}
【本国相关人物】
{persons_txt}
【本国大事记（素材，按年序）】
{_fmt_events(events)}
【任务】撰写《蜃楼策·{nation['name']}策》。
【结构】（用 markdown 二级标题分节）
## 疆域与建置 —— 地理、都城、沿革概况
## 兴亡本末 —— 以时间为序叙其国运，大事记全数编入
## 人物志 —— 择要者三五人，各叙数语
## 四邻关系 —— 与他国的盟怨格局
【要求】
1. 大事记之外不得新造大事，可在因果处着墨。
2. 若本国已亡，文末交代其亡后余波；若存续，文末落到当今局势。
3. 总量 600~1200 字。
4. {STYLE_GUIDE}
5. 只输出正文（含二级标题），不要输出一级标题，不要 JSON。"""
    return system, user, None


def render_zhuan_prompt(world, target, target_kind, events, relations):
    system = "你是太史令，撰写纪传体传记。"
    rel_txt = "\n".join(
        f"  - {r['from']} —{r['type']}→ {r['to']}：{r.get('note','')}"
        for r in relations[:15]
    ) or "  （无）"
    if target_kind == "family":
        members = "、".join(target.get("members", [])[:12]) or "不详"
        brief = f"家族：{target['name']}；源起：{target.get('origin','不详')}；成员：{members}；概况：{target.get('summary','')}"
        title = f"《黄粱传·{target['name']}家传》"
    else:
        brief = (
            f"人物：{target['name']}（别称：{'、'.join(target.get('aliases', [])) or '无'}）\n"
            f"生卒：{target.get('birth','?')} ~ {target.get('death') or '今'}；属国：{target.get('nation') or '无'}；"
            f"家族：{target.get('family') or '不详'}；身份：{'/'.join(target.get('roles', [])) or '不详'}\n"
            f"概况：{target.get('summary','')}"
        )
        title = f"《黄粱传·{target['name']}传》"
    user = f"""【世界资料】
{_fmt_world_brief(world)}
【传主】
{brief}
【相关大事记（素材，按年序）】
{_fmt_events(events)}
【相关人际】
{rel_txt}
【任务】撰写{title}。
【要求】
1. 纪传体：先叙出身来历，再依年序叙其行事，大事记中涉及传主者全数写入；不写无据的奇遇。
2. 文末以「太史曰」作评，褒贬相济，不超过120字。
3. 总量 500~1000 字。
4. {STYLE_GUIDE}
5. 只输出正文，不要输出传题，不要 JSON。"""
    return system, user, None
