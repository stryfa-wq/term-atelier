# 术语工坊（Term Atelier）实现方案

> 面向 ERP 海外技术运维的本地翻译与术语学习工作台。
> 一句话：**先学你的术语和说话方式，再翻译；模型只负责生成译文，术语、记忆和审核权留在本地。**

## 1. 目标与边界

- 用户：金蝶云星空等 ERP 产品的海外实施 / 运维 / 客服人员，需要把中文技术资料、群聊沟通、工单回复翻译成英文等多语种。
- 核心流程：`学习（技术文档 / 群聊） → 抽取候选 → 人工审核 → 入库 → 翻译时注入 → 确定性守卫复核`。
- 不做微调；模型不负责“记住什么”，只负责生成候选译文。所有已确认的术语、纠错、人设都存在本地 SQLite / JSON，可随时编辑、导出、备份。
- 不复制任何外部项目代码；全部模块按本方案自行实现。

## 2. 架构

```text
┌──────────────────────────────────────────────────────────┐
│ L3 接口层                                                 │
│  Web 工作台（FastAPI + 原生前端，开箱即用）                 │
│  CLI（translate / teach / term / learn / review / persona）│
│  MCP Server（stdio，暴露翻译 / 教学 / 术语 / 学习工具）      │
├──────────────────────────────────────────────────────────┤
│ L2 编排层（orchestrator.py，纯 Python）                    │
│  检索记忆 → 组装提示词 → 调后端 → 守卫复核 → 返回            │
├──────────────────────────────────────────────────────────┤
│ L1 确定性资产层                                            │
│  SQLite：术语 / 纠错记忆 / 人设 / 文档                      │
│  guards.py：reject-guard / 术语一致性 / 启发式质量           │
│  backends：OpenAICompatBackend（唯一真实后端）+ MockBackend  │
│  plugins：国家/行业术语包（JSON 清单 + 可选 Python 钩子）     │
└──────────────────────────────────────────────────────────┘
```

编排层不依赖任何 Agent 框架；测试时注入假后端即可离线运行。

## 3. 模块划分

| 模块 | 职责 |
|---|---|
| `models.py` | Pydantic 数据结构：TermEntry / Correction / Persona / ModelProfile / TranslationRequest / TranslationResult / LearningReport 等 |
| `normalize.py` | 文本规范化（NFKC、大小写折叠、空白折叠、去首尾标点） |
| `store.py` | SQLite schema、CRUD、品牌/版本/语言对过滤；首次运行播种示例术语与人设 |
| `config.py` | 本地配置（`data/config.json`），环境变量覆盖，API Key 读取 |
| `backends/base.py` | `LLMBackend` 协议与 `BackendError` |
| `backends/openai_compat.py` | OpenAI 兼容 `/chat/completions` 调用（httpx），错误信息可操作 |
| `backends/mock.py` | 离线演示后端：按术语与纠错记忆做确定性替换，无网络也能体验闭环 |
| `prompt.py` | 人设 + 术语表 + 纠错记忆 + 风格示例 + 插件补充 → messages |
| `guards.py` | reject 守卫、术语一致性检查、数字/长度/空译文检查 |
| `learning.py` | 文档/群聊候选抽取：优先模型 JSON，失败回退规则抽取；去重与冲突标记 |
| `plugins.py` | 扫描 `plugins/<id>/plugin.json`（术语、人设、提示词补充）+ 可选 `hooks.py` |
| `orchestrator.py` | translate / teach / add_term / save_persona / learn |
| `agent.py` | 轻量智能体循环：后台线程池执行「检索→规划→初稿→深度校订→守卫→完成」，前端轮询步骤轨迹（借鉴 agent-loop 设计思想，纯自研，无框架依赖） |
| `backends/router.py` | 端点自动探测与路由：本机 OpenAI 兼容端点优先、云端备用、初稿/校订分端、故障转移 |
| `marketplace.py` | 插件市场：内置可安装目录（法/意/葡/俄/韩/阿 + 财务/供应链/制造/计划 MRP/MPS/报表/研发/平台强化包）；插件的查看/编辑/新建/卸载均通过 Web API 完成 |
| `docparse.py` | 任意文件文本抽取：txt/md/csv/json/html/xlsx/pdf/docx/pptx，缺失依赖时给出可操作错误 |
| `erp_glossary.py` | 财务/供应链/生产制造/计划/报表/研发/平台术语数据，供内置插件与市场包共用 |
| `web.py` | FastAPI JSON API + 静态工作台 |
| `mcp_server.py` | FastMCP stdio 工具 |
| `cli.py` | argparse 子命令 |

## 4. 数据模型

所有业务数据以 `brand`（品牌）+ `version`（版本）为必填隔离维度，语言对为 `source_lang → target_lang`。

```text
terms        id, brand, version, source_lang, target_lang, domain,
             source_term, source_norm, target_term, aliases_json,
             source_ref, note, status(candidate|approved|retired),
             origin(manual|learned|seed|plugin), created_at, updated_at

corrections  id, brand, version, source_lang, target_lang, domain,
             source_span, source_norm, accepted, rejected_json,
             source_ref, note, status(candidate|approved|retired),
             origin, created_at, updated_at

personas     id, brand, version, name, lang_pair("*"|"zh-en"),
             register(formal|casual|technical), system_prompt,
             examples_json, created_at, updated_at

documents    id, brand, version, title, kind(doc|chat|other),
             source_lang, target_lang, content, learned_at, created_at
```

- 检索只使用 `status='approved'` 的术语与纠错；`candidate` 永不进入翻译链路。
- 品牌隔离：`brand` 与 `version` 精确匹配（插件术语用 `*` 表示全局）。
- 术语 `aliases` 是译文侧的可接受别名；检索以原文术语在规范化原文中的子串出现为准。

## 5. 学习闭环

1. 在 Web「学习」或 CLI `ta learn` 导入技术文档 / 群聊文本，记录到 `documents`。
2. 抽取：
   - 真实后端：提示词要求只输出 JSON（terms / corrections / notes）。
   - 演示后端或模型输出不可解析：回退规则抽取（`=`、`→`、`:`、`（English）`、`叫做/译为` 等模式），并在报告中注明。
3. 去重：同品牌/版本/语言对下，原文+译文都相同的候选跳过。
4. 冲突：同一原文出现不同译法时不自动入库，候选中附加冲突说明，交给人审。
5. 审核：Web「学习 → 待审核候选」或 CLI `ta approve/retire`，只有 `approved` 才会被检索。

## 6. 翻译链路

1. 校验请求（品牌、版本、语言对、原文非空）。
2. 检索 approved 术语、纠错记忆、匹配人设；合并已启用插件术语。
3. 组装提示词：人设 system prompt + 任务要求 + 术语表 + 纠错记忆 + 风格示例 + 插件补充；用户消息放原文。
4. 调用后端 `complete(messages)`。
5. 依次执行守卫：
   - reject-guard：译文出现禁用译法时替换为 accepted，无法安全处理则 `degraded`。
   - 术语一致性：命中术语的 target_term（或别名）未出现则写 warning。
   - 启发式质量：空译文（degraded）、数字缺失、长度比越界。
6. 返回译文、命中项、守卫状态与说明。

## 7. 插件机制

- 插件目录：`plugins/<插件id>/`，清单 `plugin.json`：

```json
{
  "id": "country-de-erp",
  "name": "德国 ERP 术语包",
  "version": "0.1.0",
  "description": "面向德语客户沟通的 ERP 术语与表达",
  "countries": ["DE"],
  "brands": ["*"],
  "versions": ["*"],
  "prompt": "与德语客户沟通时使用 Sie 尊称，句子简洁，避免口语缩写。",
  "terms": [
    {"source_term": "成本中心", "target_term": "Kostenstelle", "source_lang": "zh", "target_lang": "de"}
  ],
  "personas": [
    {"name": "德语 ERP 顾问", "lang_pair": "zh-de", "register": "formal", "system_prompt": "..."}
  ]
}
```

- 术语默认 `approved`，按语言对/品牌/版本过滤后进入检索；插件人设出现在人设页。
- 可选 `hooks.py`，实现 `on_prompt(context) -> str | dict | None`，返回字符串或 `{"system_addendum": "..."}` 追加到系统提示词；异常只记录错误，不中断翻译。
- 启停状态保存在 `data/config.json` 的 `enabled_plugins`；`null` 表示全部启用。
- 新增插件只需放文件夹并刷新页面；坏插件显示错误卡片，不影响主流程。

## 8. 人设（可编辑）

- 人设决定说话方式：称呼、语气、是否解释、面向文档还是客户。
- 字段：名称、品牌、版本、语言对（`*` 或 `zh-en`）、语域、系统提示词、示例（原文/译文成对）。
- 选择优先级：显式 `persona_id` > 品牌+版本+语言对匹配 > 全局默认。
- 内置三个人设：ERP 技术顾问、技术文档译者、客户支持工程师；全部可在 Web「人设」中修改或新建。

## 9. Windows / Linux 兼容

- 编排、存储、Web、CLI 全部纯 Python；路径用 `pathlib`，无硬编码绝对路径，无平台专属命令。
- 后端只实现 OpenAI 兼容协议，换引擎只改 `base_url` 与 `model`：
  - Windows：推荐 Ollama（`http://localhost:11434/v1`）或 llama.cpp server（`http://localhost:8080/v1`）。
  - Linux：Ollama / llama.cpp / vLLM（`http://localhost:8000/v1`）或云端 API。
- Web 默认监听 `127.0.0.1:8765`；MCP 使用 stdio，由客户端以 `.venv\Scripts\python.exe`（Windows）或 `.venv/bin/python`（Linux）启动。
- 首次使用无需模型：默认「演示模式」后端离线可跑通界面与闭环；配置真实端点后切换。

## 10. 目录结构

```text
term-atelier/
├── pyproject.toml
├── README.md
├── LICENSE
├── docs/PLAN.md
├── term_atelier/
│   ├── models.py / normalize.py / store.py / config.py
│   ├── backends/{base,openai_compat,mock}.py
│   ├── prompt.py / guards.py / learning.py / plugins.py / orchestrator.py
│   ├── web.py / mcp_server.py / cli.py
│   └── static/{index.html,styles.css,app.js}
├── plugins/
│   ├── country-de-erp/plugin.json
│   ├── country-jp-erp/plugin.json
│   └── country-es-erp/plugin.json
├── examples/                   # 云星空示例文档与术语模板（脱敏）
├── data/                       # 运行时生成：SQLite、config.json（不入库）
└── tests/
```

## 11. 开发排期（1 人）

| 阶段 | 内容 | 验证 |
|---|---|---|
| D1–D2 | models / normalize / store / config + 种子数据 | pytest：品牌隔离、候选不可检索 |
| D3–D4 | backends（OpenAI 兼容 + mock） | 假后端单测；有端点时真实调用 |
| D5–D6 | guards + prompt | 复现 rejected 译法必须命中；人设注入断言 |
| D7 | orchestrator | 无网络 mock 全链路 |
| D8 | learning + 审核 | 规则抽取/去重/冲突测试 |
| D9 | plugins + 国家术语包 | 启停、语言对过滤、坏插件不崩溃 |
| D10 | Web 工作台 | TestClient 接口测试 + 浏览器走查 |
| D11 | MCP + CLI | stdio 客户端真实调用 |
| D12 | README / 示例 / 收尾 | 双平台命令核对、全量 pytest |

## 12. 验收标准

- `pytest` 全绿；演示模式下 Web 可完成：导入文档 → 抽取候选 → 审核 → 翻译时术语命中 → 守卫通过。
- 纠错闭环：`teach` 写入 rejected/accepted → 下次译文出现 rejected → reject-guard 改写或标 degraded。
- 品牌隔离：A 品牌的术语不会在 B 品牌请求中命中。
- 人设可编辑并体现在提示词中；插件启停即时生效，语言对隔离正确。
- 配置真实 OpenAI 兼容端点后，Web / CLI / MCP 均能返回模型译文。
- 无硬编码绝对路径；README 给出 Windows PowerShell 与 Linux bash 两套启动方式。
