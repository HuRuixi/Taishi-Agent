# 太史Agent

虚构世界修史引擎：由设定正推或倒推世界历史，并以三种体例持续修撰、维护史书。

## 三种史书

| 书 | 体例 | 位置 |
|---|---|---|
| 幻梦通鉴 | 全局世界编年史 | `世界观A/幻梦通鉴.md` |
| 蜃楼策 | 国别体史书 | `世界观A/蜃楼策/xx策.md` |
| 黄粱传 | 家族、个人纪传体 | `世界观A/黄粱传/xx传.md`（家传为 `xx家传.md`） |

每个世界观同时维护一份 `worldview.json`（纪元、大事、国家、人物、家族、关系、设定的权威数据），
史书 markdown 由其渲染而来；每添加一条新设定，史官会将其融入既有体系（归并同名条目、
调和冲突并记录 retcon），只重修受影响的卷帙。

## 运行

零第三方依赖（Python 3.10+ 标准库）：

```bash
python run.py --seed-demo --open
```

- `--seed-demo`：创建示例世界观「苍澜大陆」（无需 API，含已成形的通鉴/策/传）
- `--open`：自动打开浏览器；默认地址 http://127.0.0.1:8642

## 使用流程

1. 右上角「设置」：选提供商（DeepSeek / OpenAI / OpenRouter / Gemini 兼容端点 / 自定义），
   填 Base URL、API Key，并按任务选择模型（推演 / 整合 / 修史，留空则用默认模型）。
2. 左侧「新开世界观」：填名称与世界底座，选**正推**（底座是前提，推演后世）或
   **倒推**（底座是现世，回溯前史）。
3. 「推演」页点开始推演：先搭纪元骨架，再逐纪生成大事记、整理名录，最后修撰
   《幻梦通鉴》与主要的策、传。
4. 「添加设定」：新设定会被翻译为事件/名录/关系的增删改融入体系，受影响史书自动重修；
   可填历史原型并勾选「联网考据」，Agent 会联网检索该原型、提炼肌理后参考。
   - **调和模式（默认）**：旧史主干不动，新设定委曲融入，冲突处以 retcon 笔记说明。
   - **吃书模式**：新设定为绝对正史——矛盾的旧事件被改写或删除，矛盾的国家/人物/家族
     被除名（其史书一并焚毁、从其他事件与关系中抹去），随后《幻梦通鉴》与全部已修史书
     联动重修。删除范围与理由记录在设定一览中。
5. 「时间线」页按纪元浏览大事，可按国家/人物/存疑级别（史实/推测/传说）过滤；
   「人物」页看关系图；「史书」页阅读与重新修撰任意卷帙，也可为未立传者按需修策立传。

## 数据与配置

- `config.json`：API 配置（前端保存即生成）
- `worlds/<世界观>/worldview.json`：权威世界数据
- `worlds/<世界观>/幻梦通鉴.md`、`蜃楼策/`、`黄粱传/`：史书
- 所有 LLM 调用 token 用量累计在各世界 `worldview.json` 的 `usage` 字段

## HTTP API（节选）

- `GET/POST /api/config`、`POST /api/config/test`
- `GET/POST /api/worlds`、`GET /api/world/{name}`
- `PATCH /api/world/{name}`：编辑世界观 `{new_name?, premise?, direction_default?}`（改名会重命名整个目录）
- `DELETE /api/world/{name}`：删除整个世界观
- `PUT /api/world/{name}/book` `{path, content}`：保存用户编辑的史书 markdown
- `DELETE /api/world/{name}/book?path=...`：删除某卷史书（同时清理索引，使其回到"待修"列表）
- `POST /api/world/{name}/derive` `{direction, focus}`
- `POST /api/world/{name}/settings` `{content, direction, prototype, use_web, retcon}`（retcon=吃书模式）
- `POST /api/world/{name}/prototype` `{query}`（联网考据）
- `POST /api/world/{name}/render` `{book: "tongjian" | "ce:国名" | "zhuan:人名" | "jiazhuan:家族名"}`
- `GET /api/world/{name}/books`、`GET /api/world/{name}/book?path=...`
- 长任务返回 `{job_id}`，以 `GET /api/jobs/{id}` 轮询日志与结果

## 设计要点

- **权威数据与叙事分离**：`worldview.json` 是唯一事实来源；史书 markdown 是可重建的视图，
  通鉴按纪元分卷缓存（`tongjian_sections`），局部更新只重修变动卷。
- **结构化 LLM 调用**：所有调用均为「一个 prompt → 严格 JSON」，带多级 JSON 提取回退；
  prompt 内置一致性铁律（上下文专名优先、冲突须显式 retcon）与文风约束（文白相间、反 AI 腔）。
- **正推/倒推同构**：方向只影响推演框架与存疑级别（倒推的远古之事多标「推测」「传说」），
  合并与修史管线完全复用。
- **联网考据**：DuckDuckGo HTML 检索 + 正文抽取（标准库实现），
  考据笔记存入世界观，供整合与推演参考，并保留来源链接。
