import argparse
import webbrowser

from taishi.server import serve


def seed_demo():
    from taishi.models import (
        add_relation,
        refresh_year_texts,
        set_eras,
        upsert_event,
        upsert_named,
    )
    from taishi.store import WorldStore

    store = WorldStore()
    name = "苍澜大陆"
    if store.exists(name):
        print(f"示例世界观「{name}」已存在，跳过。")
        return
    world = store.create(
        name,
        "苍澜大陆，四面临海，中贯澜江。先民逐水草而居，渐成城邦。"
        "三百年前铁器传入，诸邦并起；澜江下游的苇泽国以舟楫之利称霸，"
        "北方高原的砺山部以铁骑著称。当今之世，苇泽王室衰微，诸侯并立，山雨欲来。",
        "forward",
    )
    set_eras(
        world,
        [
            {"name": "逐水纪", "start_year": 1, "end_year": 120, "theme": "先民沿澜江定居，城邦初兴"},
            {"name": "铁火纪", "start_year": 121, "end_year": 240, "theme": "铁器北来，诸邦征战兼井"},
            {"name": "泽霸纪", "start_year": 241, "end_year": 330, "theme": "苇泽国舟师称霸，号令下游"},
            {"name": "衰澜纪", "start_year": 331, "end_year": 400, "theme": "王室衰微，诸侯并立"},
        ],
    )
    nations = [
        {"name": "苇泽国", "aliases": ["苇泽"], "founded": 96, "capital": "芦港", "summary": "澜江下游水乡霸主，以舟师与渔盐立国", "status": "active"},
        {"name": "砺山部", "aliases": ["砺山"], "founded": 150, "capital": "铁岩城", "summary": "北方高原铁骑之邦，善冶铁", "status": "active"},
        {"name": "栖霞城", "founded": 210, "capital": "栖霞城", "summary": "澜江中游商埠，夹缝求存", "status": "active"},
    ]
    persons = [
        {"name": "苇泽哀公", "aliases": ["哀公"], "birth": 300, "death": 358, "nation": "苇泽国", "roles": ["君主"], "summary": "苇泽末代强主，晚年失政", "status": "dead"},
        {"name": "拓跋砺", "birth": 330, "death": None, "nation": "砺山部", "roles": ["首领", "将领"], "summary": "砺山少主，屡寇澜江", "status": "alive"},
        {"name": "沈汐", "birth": 335, "death": None, "nation": "栖霞城", "roles": ["商人", "城主"], "summary": "以盐铁贸易起家，执掌栖霞", "status": "alive"},
    ]
    families = [
        {"name": "苇泽王氏", "origin": "芦港", "summary": "苇泽国统治家族，世掌舟师", "members": ["苇泽哀公"]},
        {"name": "沈氏", "origin": "栖霞城", "summary": "商贾世家，三代经营盐铁", "members": ["沈汐"]},
    ]
    events = [
        {"year": 12, "title": "先民渡澜", "summary": "先民乘苇筏渡澜江，于下游泽地定居，结芦为屋。", "location": "澜江下游", "nations": [], "persons": [], "tags": ["迁徙"], "certainty": "传说"},
        {"year": 96, "title": "苇泽建国", "summary": "泽地诸寨共推苇氏为盟主，筑芦港，国号苇泽。", "location": "芦港", "nations": ["苇泽国"], "persons": [], "tags": ["建国"], "certainty": "史实"},
        {"year": 121, "title": "铁器北来", "summary": "高原商队携铁器南下，农具与兵器俱变，诸邦始兴征战。", "location": "砺山", "nations": ["砺山部"], "persons": [], "tags": ["技术", "战争"], "certainty": "史实"},
        {"year": 243, "title": "舟师定澜", "summary": "苇泽舟师大败中游联军于栖霞渡，下游诸邦尽附，岁贡渔盐。", "location": "栖霞渡", "nations": ["苇泽国", "栖霞城"], "persons": [], "tags": ["战争", "称霸"], "certainty": "史实"},
        {"year": 312, "title": "哀公即位", "summary": "苇泽哀公即位，初尚有为，重修芦港水门，舟师复振。", "location": "芦港", "nations": ["苇泽国"], "persons": ["苇泽哀公"], "tags": ["即位"], "certainty": "史实"},
        {"year": 349, "title": "铁骑饮马", "summary": "拓跋砺率砺山铁骑南寇，饮马澜江北岸，苇泽水师不能制于陆。", "location": "澜江北岸", "nations": ["砺山部", "苇泽国"], "persons": ["拓跋砺"], "tags": ["战争"], "certainty": "史实"},
        {"year": 358, "title": "哀公之丧", "summary": "哀公卒，三子争立，舟师分裂，诸侯始不朝。", "location": "芦港", "nations": ["苇泽国"], "persons": ["苇泽哀公"], "tags": ["政变"], "certainty": "史实"},
        {"year": 366, "title": "沈汐主栖霞", "summary": "沈汐以盐铁之利结好南北，被举为栖霞城主，中立通商。", "location": "栖霞城", "nations": ["栖霞城"], "persons": ["沈汐"], "tags": ["政治", "经济"], "certainty": "史实"},
    ]
    for n in nations:
        upsert_named(world, "nations", "n", n)
    for p in persons:
        upsert_named(world, "persons", "p", p)
    for f in families:
        upsert_named(world, "families", "f", f)
    for ev in events:
        upsert_event(world, ev)
    add_relation(world, "拓跋砺", "苇泽哀公", "仇敌", "铁骑南寇，屡败苇泽")
    add_relation(world, "沈汐", "拓跋砺", "盟友", "以铁器贸易结好砺山")
    refresh_year_texts(world)
    world["tongjian_intro"] = (
        "盖闻沧溟之滨，有大陆曰苍澜。澜江贯其中，孕育百族。自先民逐水，"
        "至于诸侯并立，凡四百年。太史Agent采其遗闻，编年纪事，作为此鉴，"
        "以考兴亡之迹焉。"
    )
    world["tongjian_sections"] = {
        "逐水纪": "〔逐水纪12年〕先民乘苇筏渡澜江，于下游泽地定居，结芦为屋，渔猎而生。此后百年，村寨棋布，渐有城邦之形。\n\n太史曰：逐水而居，民之始也；泽国之基，实肇于此。",
        "铁火纪": "〔铁火纪121年〕高原商队携铁器南下，农具与兵器俱变，诸邦始兴征战。砺山部善冶铁，渐强。\n\n太史曰：铁火之利，可以富国，亦可以焚身。",
        "泽霸纪": "〔泽霸纪243年〕苇泽舟师大败中游联军于栖霞渡，下游诸邦尽附，岁贡渔盐。苇泽之霸，于斯为盛。",
        "衰澜纪": "〔衰澜纪312年〕苇泽哀公即位，初尚有为，重修芦港水门，舟师复振。\n\n〔349年〕拓跋砺率砺山铁骑南寇，饮马澜江北岸，苇泽水师不能制于陆。\n\n〔358年〕哀公卒，三子争立，舟师分裂，诸侯始不朝。\n\n〔366年〕沈汐以盐铁之利结好南北，被举为栖霞城主，中立通商。\n\n太史曰：泽霸之衰，非一日之故；内政不修，而外侮乘之。",
    }
    store.save(name, world)
    lines = [
        f"# 幻梦通鉴 · {name}",
        "",
        "> 太史Agent 撰 · 全局世界编年史",
        "",
        world["tongjian_intro"],
        "",
    ]
    for era in world["calendar"]["eras"]:
        text = world["tongjian_sections"].get(era["name"])
        if not text:
            continue
        lines.append(f"## {era['name']}（{era['start_year']} ~ {era['end_year']} 年）")
        lines.append("")
        lines.append(text)
        lines.append("")
    store.write_book(name, "幻梦通鉴.md", "\n".join(lines))
    store.write_book(
        name,
        "蜃楼策/苇泽国策.md",
        "# 蜃楼策 · 苇泽国策\n\n> 太史Agent 撰 · 国别史\n\n"
        "## 疆域与建置\n\n苇泽国居澜江下游，泽国千里，芦港为其都，水门双重，舟师所聚。\n\n"
        "## 兴亡本末\n\n逐水纪96年，泽地诸寨共推苇氏为盟主，国号苇泽。泽霸纪243年，舟师大败中游联军于栖霞渡，遂霸下游。衰澜纪312年，哀公即位，初尚有为；349年，砺山铁骑南寇，不能制于陆；358年哀公卒，三子争立，舟师分裂，霸业遂衰。\n\n"
        "## 人物志\n\n苇泽哀公：末代强主，晚年失政，卒后国乱。\n\n"
        "## 四邻关系\n\n北有砺山铁骑之患，西有栖霞商埠之中立。\n",
    )
    store.write_book(
        name,
        "黄粱传/沈汐传.md",
        "# 黄粱传 · 沈汐传\n\n> 太史Agent 撰 · 纪传体史书\n\n"
        "沈汐者，栖霞人也，世业盐铁。少随父兄泛舟澜江，遍历诸邦，识南北之情。"
        "衰澜纪349年，砺山铁骑饮马北岸，商路几绝，汐独以铁器贸易结好拓跋砺，商道复通。"
        "366年，国人举汐为城主，中立通商，栖霞以安。\n\n"
        "太史曰：沈汐以一介商贾，周旋于水陆两强之间，其身家与一城俱存，可谓知几矣。\n",
    )
    world = store.load(name)
    from taishi.models import find_named

    weize = find_named(world["nations"], "苇泽国")
    shenxi = find_named(world["persons"], "沈汐")
    if weize:
        world["book_index"]["ce"][weize["id"]] = "蜃楼策/苇泽国策.md"
    if shenxi:
        world["book_index"]["zhuan"][shenxi["id"]] = "黄粱传/沈汐传.md"
    store.save(name, world)
    print(f"示例世界观「{name}」已创建。")


def main():
    parser = argparse.ArgumentParser(description="太史Agent：虚构世界修史引擎")
    parser.add_argument("--port", type=int, default=8642)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--seed-demo", action="store_true", help="创建示例世界观（无需API）")
    parser.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    args = parser.parse_args()
    if args.seed_demo:
        seed_demo()
    if args.open:
        webbrowser.open(f"http://{args.host}:{args.port}")
    serve(port=args.port, host=args.host)


if __name__ == "__main__":
    main()
