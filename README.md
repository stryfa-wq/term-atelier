# 术语工坊 · Term Atelier

面向 **ERP 海外技术运维** 的本地翻译工作台。

> 先学你的术语和说话方式，再翻译。模型只负责生成候选译文；术语、纠错记忆、人设与审核权都留在你自己的电脑上。

它解决一个很具体的问题：把金蝶云星空（或任何品牌/版本）的技术文档、群聊、工单喂给它，抽取专业术语和"不要这样译、要那样译"的纠错，人工审核后，翻译时自动注入提示词，再用确定性守卫复核译文——不同品牌、不同版本、不同国家语言的术语互不串味。

## 开箱即用

**不需要模型、不需要联网**：默认「演示模式」会离线跑通全部流程（学习 → 审核 → 翻译 → 守卫 → 纠错）。想用真实模型时，在「设置」里改成任意 OpenAI 兼容端点即可。

### 启动

```bash
# Linux / macOS
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -e .

# Windows PowerShell
uv venv --python 3.12
.\.venv\Scripts\Activate.ps1
uv pip install -e .

# 然后（两个平台一样）
ta serve
# 浏览器打开 http://127.0.0.1:8765
```

如果 `ta` 命令不在 PATH，也可以直接 `python -m term_atelier serve`。

### 三步上手

1. **设置工作范围**：左上角填品牌（如 `kingdee_cloud_star`）和版本（如 `v8`），按 Enter。术语和记忆按品牌+版本严格隔离。
2. **学习**：进「学习」页，粘贴一段技术文档或群聊，也可以直接拖入任意文件（PDF / Word / Excel / PPT / txt / md / csv / html 等，自动提取文本填入编辑框）。支持 `成本中心 = Cost Center`、`成本中心（Cost Center）`、`凭证不要翻译成 Certificate，应该翻译成 Voucher` 等写法，点「开始学习」→ 在「待审核候选」里点「启用」。只有启用的条目才进翻译链路。
3. **翻译**：进「翻译」页输入原文，选择人设/语言对，点「翻译」。结果页会显示命中的术语、纠错记忆、守卫状态和实际发给模型的提示词。对不满意的译文点「这译法不对…」，一条纠错记忆就此诞生。

## 功能

| 能力 | 说明 |
|---|---|
| 学习闭环 | 技术文档/群聊/任意文件（PDF、Word、Excel、PPT、文本）→ 文本抽取 → 候选抽取（模型 JSON 优先，规则回退）→ 去重/冲突标记 → 人审 → 入库。不做微调。 |
| 品牌隔离 | 每条术语/纠错都带 `brand + version + 语言对`，检索时严格匹配。云星空的术语不会混进别的品牌。 |
| 人设可编辑 | 三个专业内置人设 + 五个拟人化预设（老李 · 财务老兵、Mia · 海外客服、陈工 · 实施顾问、老周 · 计划与供应链、阿杰 · 研发项目），可编辑、复制、新建。 |
| 插件市场 | 内置 5 个包（英/德/日/西 + ERP 全模块 280+ 条术语）；市场里还能一键安装法/意/葡/俄/韩/阿语，以及财务、供应链、生产制造、计划 MRP/MPS、报表 BI、研发管理、平台权限等强化包。**每个插件都能在界面里查看、编辑、新建、卸载**，无需手写 JSON。按语言对过滤，不同语言自动启用不同包。 |
| 确定性守卫 | reject-guard（禁用译法改写）、术语一致性、启发式质量（数字/长度/空译文）。 |
| 智能体循环 | 单窗口、后台执行、前端轮询：检索 → 规划 → 初稿 → 深度校订（多轮）→ 守卫 → 完成，思考轨迹逐步可见。 |
| 多后端 | 一套 OpenAI 兼容协议对接 Ollama / llama.cpp / vLLM / 云端 API。 |
| 自动适配 | 配置 DeepSeek 后仍会自动探测本机模型：本机能用就用本地，找不到自动走云端；智能体初稿/校订还可分别指定本地/云端，端点故障自动转移。 |
| 多模型管理 | 设置页可保存多个模型（本地/云端），每个模型可编辑、测试连接、删除；翻译页顶部显示当前模型并可下拉切换。 |
| 多入口 | Web 工作台、CLI（`ta`）、MCP Server（stdio）。 |

## 接真实模型

翻译页现在是**一个统一窗口**：输入原文，点「开始智能翻译」，后台智能体在独立线程里执行多步循环，页面每 300ms 轮询一次进度。打开「深度思考」时，模型会先生成初稿，再由校订提示词对照已审核术语/纠错做 1 轮自校订（最多可配 2–4 轮），最后交给确定性守卫复核。每一步的标题、摘要与耗时都会展开在窗口里，最终译文直接写在轨迹下方。演示模式下校订会发现译文未变并停止，不会空转。

**快捷键**：`Ctrl/Cmd+Enter` 开始翻译 · `Ctrl/Cmd+Shift+C` 复制译文 · `Ctrl/Cmd+Shift+T` 对译文纠错。运行完成后「复制译文」「这译法不对」按钮会自动启用；复制在非 HTTPS 环境下也有兼容回退。

该循环借鉴了智能体"后台运行 + 轮询轨迹 + 多步推理"的设计思想，但完全用纯 Python 自研（线程池 + 内存运行记录），**不依赖 DSH 或任何 Agent 框架**——不必安装 Node 运行时或额外插件，开箱即用。相关 API：

```text
POST /api/agent/translate   { text, brand, version, deep, max_rounds, ... } → { run_id, status }
GET  /api/agent/runs/{id}   → { status, steps:[...], result:{...}, error }
```

在「设置」页有两个入口：

- **我的模型**：添加/保存多个模型（本地或云端），每个可「设为当前」「测试」「编辑」「删除」。翻译页顶部的模型下拉会列出它们，当前使用的模型会显示为标签，点一下即可切换。
- **推理后端**：选择「演示模式 / ★ 自动适配 / OpenAI 兼容端点」并配置探测与路由。

直接填地址和模型名的传统方式：

| 引擎 | Base URL | 说明 |
|---|---|---|
| Ollama | `http://localhost:11434/v1` | Windows / Linux 都可，模型名填本机已拉取的模型如 `qwen2.5:14b` |
| llama.cpp server | `http://localhost:8080/v1` | 启动 `llama-server` 后填对应模型名 |
| vLLM | `http://localhost:8000/v1` | Linux 服务端，命令 `vllm serve <model>` |
| 云端 API | 服务商给出的地址 | 填 API Key；密钥保存在本机 `data/config.json` |

> 如果某个模型添加后显示为当前模型，翻译和智能体循环都会固定走它；取消选用后恢复自动探测/智能路由。

Windows 推荐 Ollama 或 llama.cpp；需要 vLLM 高并发时在 Linux / WSL2 上部署。换引擎只改地址和模型名，业务代码不变。

### 自动适配本机模型（推荐）

设置页选「★ 自动适配」并填好云端 API Key（如 DeepSeek）后，系统会：

1. 启动时按顺序探测 `localhost:11434`（Ollama）、`8080`（llama.cpp）、`8000`（vLLM）、`1234`（LM Studio），第一个返回 `GET /v1/models` 成功的即为本机端点；
2. 能探测到本机模型 → 用它翻译（快、数据不出本机）；探测不到 → 自动走云端 DeepSeek；
3. 智能体深度思考时，默认**初稿走本地、深度校订走云端**（本地快、云端强），可在「智能路由」里分别开关；
4. 任一端点调用失败，若开启「端点故障自动转移」，自动切到另一端点重试；
5. 「端点状态」卡片实时显示探测结果与上次使用的端点，启动本地模型后点「刷新探测」即可热切换，无需改代码或重启。

相关 API：`GET /api/backend/status`（探测状态）、`POST /api/backend/refresh`（重新探测）、`POST /api/settings/test` 传 `{"backend":"auto"}` 直接测试自动探测。环境变量也可覆盖：`TERM_ATELIER_CLOUD_API_KEY`、`TERM_ATELIER_ROUTING_MODE`。

## 按用途分配模型（借鉴任务分工的思路）

借鉴了 MaiBot 把模型按任务分工的配置思路（只借鉴设计，代码全部自写）：设置页「按用途分配模型」可以为 **翻译初稿 / 深度校订 / 学习抽取 / 人设提炼** 四类任务各自指定模型，并单独设置超时与 max_tokens。

- 典型用法：本机小模型跑初稿（快、私密），DeepSeek 跑深度校订和人设提炼（质量高）；学习抽取指定一个便宜模型并给 60 秒超时。
- 优先级：**任务指定模型 → 语言对/业务域专用模型 → 当前选用模型 → 自动路由**。
- 任务超时对自动探测到的本机/云端端点同样生效，慢任务不再拖累整条流水线。
- 同一页还能调「文档上传上限 / 学习文本上限」（MB），大手册截取导入不再受固定 8 MB 限制。

## 用小模型完成特定翻译

小模型不需要什么都翻。给它一个**限定范围**（语言对 / 业务域），再用术语表、人设和守卫兜底，特定 ERP 场景可以又快又稳：

1. **添加模型**：设置页「我的模型 → 添加模型」，填本地小模型（如 Ollama 的 `qwen2.5:3b` / `qwen2.5:7b`）的 Base URL 和模型名。
2. **限定范围**（可选）：
   - 「专用语言对」如 `zh-en` 或 `*-en`（留空=所有语言）
   - 「专用业务域」如 `财务`（留空=所有业务）
   匹配的请求会优先交给这个小模型；不匹配的仍走当前模型或自动路由。
3. **给它专属知识**：启用对应插件（财务/供应链/计划/研发等），选好品牌+版本和术语表，必要时切到合适人设。术语会在提示词里被强制注入。
4. **建议关闭「深度思考」**（或把校订任务交给云端强模型），小模型专注初稿会更快、更稳；最终仍经过三道确定性守卫复核数字、术语、禁用译法。

这样即使 3B/7B 的小模型，只要只处理"中文→英文的财务单据"这一类任务，配合 280+ 条术语的 `erp-core-en` 插件和纠错记忆，日常海外运维翻译基本够用。确实需要更强效果时，再把这套已审核的术语/纠错/人设数据用于 LoRA 微调，然后把微调后的模型同样作为「我的模型」接进来即可。

## 历史对话：纠错在人设里长出来

每一次翻译都会自动留档（SQLite `history` 表），「历史对话」页可以回看、搜索、删除。关键是它把**对话里的修改**变成记忆：

- **改译文 = 记纠错**：在翻译页点「修改译文」或在历史页点「修改」，旧译文自动记为“被拒绝”、新译文记为“认可”并立即启用——不用打开纠错页手填。
- **从历史提炼人设**：「历史对话」或「人设」页点「从历史提炼人设」，工坊会把最近的对话（优先取你人工修改过的）和已启用纠错喂给模型，产出一个可编辑的新人设（语气规则 + 风格示例）。模型不可用时按规则回退，离线也能用。
- 提炼出的人设是普通本地人设：可继续编辑、复制、删除；内置人设同样可编辑（只是不可删除），插件人设的修改会存为本地覆盖，删掉覆盖即恢复插件原版。

这样闭环就完整了：翻译 → 人工修改 → 自动纠错 → 历史提炼人设 → 下一次翻译更像你们的说话方式。

## 不同语言启用不同插件（自动，无需切换）

每个插件的清单里用 `source_langs` 和 `target_langs` 声明它在哪组语言对下生效。翻译时系统按当前请求的源语言、目标语言自动挑选匹配的插件，把它的术语、提示词补充和人设注入本次翻译。例如：

| 当前翻译 | 自动生效的插件 |
|---|---|
| 中文 → 英文 | 英语 ERP 术语包（`target_langs: ["en"]`） |
| 中文 → 德文 | 德国 ERP 术语包（`target_langs: ["de"]`） |
| 中文 → 日文 | 日本 ERP 术语包（`target_langs: ["ja"]`） |

同一包也可服务多种语言：把 `target_langs` 写成 `["en", "de"]` 即可。`brands`、`versions` 同理可做品牌/版本过滤，写 `["*"]` 表示通用。人设的 `lang_pair` 支持精确值（`zh-en`）和单边通配（`*-en` 表示"翻译成英文都用它"，`zh-*` 表示"从中文翻出去都用它"）。

也可用环境变量覆盖配置：`TERM_ATELIER_BACKEND`、`TERM_ATELIER_BASE_URL`、`TERM_ATELIER_API_KEY`、`TERM_ATELIER_MODEL`、`TERM_ATELIER_DATA`。

## 批量学习与插件制作

- **文件夹批量学习**：「学习」页点「选择文件夹批量学习」，浏览器里选中整个手册目录，工坊逐个解析支持的文档（PDF/Word/Excel/PPT/txt/md/csv/html…），逐个抽取候选术语与纠错，页面上实时显示进度和汇总；重复术语自动跳过，上限可在设置页调整。
- **插件可以引用已维护的人设**：插件编辑器里有「引用已维护的人设」勾选列表——插件只**引用**人设库里的条目（存成 `persona_refs`），人设本身仍在「人设」页维护、改了立即生效；「插件自带人设」文本框则用于打包分享预置人设。
- **学到的东西在哪**：没有单独的「知识库」页——术语表 + 纠错记忆 + 人设 + 历史对话合起来就是工坊的知识库。学习产出的候选先进入术语表/纠错记忆的待审核队列，启用后才参与翻译。
- **插件不用写代码**：插件页顶部有「怎么制作插件」折叠说明。最快是点「＋ 新建插件」填表（术语每行一条 `源 => 目标 | 域 | 别名`），保存即生成插件文件夹并生效；也可以手动在 `plugins/` 放一个 `plugin.json`（术语、人设写在同一个文件里）后点「重新扫描」；或从插件市场一键安装。

## 插件：自己做一个国家术语包

最简单的方式：打开「插件市场」页，点右上角「＋ 新建插件」，在表单里填名称、语言对、术语（每行 `源词 => 目标词 | 域 | 别名`）和人设即可，保存即时生效；已安装的插件点「查看 / 编辑」可随时修改术语、提示词和人设，点「卸载」删除。市场里可一键安装法/意/葡/俄/韩/阿语，以及财务、供应链、生产制造、计划 MRP/MPS、报表 BI、研发管理、平台权限等强化包（每包 30–50 条术语）。

底层仍是 `plugins/<id>/plugin.json` 清单（也支持可选的 `hooks.py`），高级用户可以直接编辑文件后点「重新扫描」。清单结构见 `plugins/country-de-erp/plugin.json`：

```json
{
  "id": "country-fr-erp",
  "name": "法国 ERP 术语包",
  "version": "0.1.0",
  "description": "面向法语客户",
  "countries": ["FR"],
  "brands": ["*"],
  "versions": ["*"],
  "source_langs": ["zh", "en"],
  "target_langs": ["fr"],
  "prompt": "用法语敬称 vous，保留产品名与错误码原文。",
  "terms": [
    {"source_term": "成本中心", "target_term": "Centre de coûts", "source_lang": "zh", "target_lang": "fr"}
  ],
  "personas": [
    {"name": "法语 ERP 顾问", "lang_pair": "zh-fr", "tone": "formal", "system_prompt": "..."}
  ]
}
```

可选 `hooks.py`，实现 `on_prompt(context) -> str | {"system_addendum": "..."}` 即可往系统提示词追加内容；钩子报错会被隔离，不会影响翻译。插件可按品牌、版本、语言对过滤，坏插件只显示错误卡片。

## CLI

```bash
ta translate --text "保存凭证失败" --brand kingdee_cloud_star --version v8
ta translate --file doc.txt --target en --json
ta learn --file examples/kingdee_finance_terms.md
ta term list --brand kingdee_cloud_star --version v8
ta term add --source-term 成本中心 --target-term "Cost Center" --approve
ta review
ta persona list
ta config set --backend openai --base-url http://localhost:11434/v1 --model qwen2.5:14b
ta serve --port 8765
```

## MCP Server

给 Claude Desktop / Cursor / DeepSeek Harness 等客户端配置 stdio 服务器：

```json
{
  "mcpServers": {
    "term-atelier": {
      "command": "/绝对路径/term-atelier/.venv/bin/python",
      "args": ["-m", "term_atelier.mcp_server"]
    }
  }
}
```

Windows 用 `.venv\\Scripts\\python.exe`。暴露工具：`translate_erp_text`、`teach_correction`、`upsert_term`、`list_memory`、`learn_from_text`、`list_plugins`。

## 目录结构

```text
term-atelier/
├── docs/PLAN.md          # 实现方案
├── term_atelier/
│   ├── models.py / normalize.py / store.py / config.py
│   ├── backends/         # openai_compat + mock + protocol
│   ├── prompt.py / guards.py / learning.py / plugins.py / orchestrator.py
│   ├── web.py            # FastAPI + 原生前端
│   ├── static/           # index.html / styles.css / app.js（无构建步骤）
│   ├── cli.py / mcp_server.py
├── plugins/              # 英/德/日/西 + erp-core-en 全模块术语包
├── examples/             # 云星空术语与群聊样例（脱敏）
├── data/                 # 运行时生成：atelier.db + config.json（不入库）
├── term_atelier/erp_glossary.py  # 财务/供应链/制造/计划/报表/研发/平台术语数据
└── tests/                # pytest：存储/守卫/编排/学习/插件/Web/MCP/模型/文档解析
```

## 测试

```bash
uv run pytest
```

66 项测试全部离线可跑（假后端 + TestClient + 真实 MCP stdio 往返），无需模型或网络。

## 开源边界

主仓库 Apache 2.0（有明确专利授权，企业场景更友好）。开源的是编排器、存储、守卫、后端适配、MCP/CLI/Web 和示例模板；**客户现场整理的高置信术语表、纠错记忆和风格档案不要提交到公开仓库**，备份 `data/` 目录即可迁移。

一句话：编排与记忆层纯 Python + SQLite，Windows/Linux 零差异；推理后端唯一抽象是 OpenAI 兼容协议；学习是"候选 → 人审 → 入库"的确定性流水线；插件和人设都是可编辑的本地资产。
