# TJU_Agentic_Rag
服务于天津大学的校园知识检索


## 记忆书架与知识商城

在项目根目录安装依赖并启动原有 FastAPI 应用。启动时会在配置的数据库中自动补齐十张 `market_` 表。商城沿用现有的 SQLite 或 PostgreSQL，无需另起文件服务器、Redis 或向量数据库。

```bash
python -m pip install -e '.[dev]'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 [记忆书架](http://127.0.0.1:8000/api/v1/market)，也可以从校园对话页进入。商城使用独立登录，注册赠送 100 演示积分，不涉及现金交易。建议用两个浏览器窗口分别模拟作者和买家。

1. 作者注册后点「制作记忆包」，上传 [演示笔记](examples/记忆包演示.md)，填写名称、简介和 10 积分的价格。生成草稿，核对原文后确认上架。
2. 买家在另一浏览器注册，搜索商品并确认支付。一次交易对应一份长期授权。打开「交易记录」可核对双方余额分别为 110 和 90 积分。若下载失败，进入「我的书架」重试，无需重复付款。
3. 买家进入「记忆问答」，问“星桥读书会的暗号是什么？”并展开来源，核对引文中的“雨后的银杏”。可同时启用多份记忆包。停用后不再检索，移出本机只删除本地副本。
4. 作者在「我的发布」更新内容后，版本递增并自动下架，需要重新确认上架。下架仅停止新购买，原买家可直接下载最新版。只有未售出且已下架的包可以永久删除。

### 本机笔记、追问和自测

在「我的书架」点「新建本机笔记」，粘贴文字或导入 UTF-8 TXT、Markdown 文件。笔记按账号保存在当前浏览器的 IndexedDB，未加密，也不会自动同步。清理网站数据前请导出备份。登录和加载页面仍需联网。

「记忆问答」在当前页面保留最近五轮记录。简短追问通过规则关联前文，切换话题时可以清空记录。「只查书架」仅命中本机笔记时在浏览器直接显示原文。即使开启 AI，本机笔记正文也不会自动提交给模型。使用 AI 或校园查询时，问题及相关前文问题可能离开浏览器，请避免把隐私内容写进问题。

「书架自测」从已启用的本地资料中按规则抽取最多十道填空题。提交后可查看得分、错题和原文出处。题目数量取决于资料中可识别的定义、引文和数字等内容。

### 选购、评价和推荐

上架时可选一段连续原文供买家免费试读，最多 120 字且不超过正文的一半。下架或更新版本后需要重新选择。作者可在「我的发布」下架商品，直接修改名称、简介、分类和价格后重新上架。改价不影响已有订单。

制作记忆包时可以选择分类。旧商品归入“其他”。买家可在书架上给已购商品评 1 到 5 分并填写简评，修改评价会替换原有记录。商品展示评分均值与匿名简评，保留评价时的版本号。商城支持搜索、分类筛选和排序。“为我推荐”优先展示已购同类中尚未拥有的商品，再按评分排序，计算在浏览器完成。

### 图谱、学习偏好和交易管理

把 [图谱练习](examples/图谱练习.md) 作为本机笔记导入，打开「记忆图谱」。点击相邻节点切换中心，查看段号和出处，再点「围绕节点提问」。规则识别定义和包含关系，相同文本归并，疑似冲突并列。每次命中会提高后续排序权重，30 天衰减一半。「清除学习偏好」会重置本账号本浏览器的命中统计。收藏、购物车和偏好保存在 localStorage。购物车按商品逐笔确认，余额和价格由后端复核。

「我的发布」显示个人销售统计与账号 ID。站点维护者可以在本机 `.env` 中将 `MARKET_ADMIN_ID` 设为指定管理员的完整账号 ID，重启服务后该账号可进入「管理后台」。默认无人拥有管理权限。审核采用上架后巡查方式，管理员可查看在售商品信息与举报，暂停销售、驳回举报、解除暂停、停用或恢复账号。暂停不会撤回已购授权。解除暂停后由作者决定是否重新上架。停用会注销该账号的会话，已下载资料仍在原设备。

[课程交付计划](docs/course/PLAN.md) · [设计图](docs/course/diagrams.md) · [实验与报告](docs/course/report.md) · [演示与答辩](docs/course/defense.md) · [幻灯片](docs/course/defense.pptx)

### 选择问答来源

| 知识来源 | 系统行为 |
| --- | --- |
| 只查书架（默认） | 匹配本机已启用的自制和已购记忆。关闭 AI 时，问题留在浏览器，只上传匹配编号与版本。 |
| 自动选择 | 问题交给本站规则规划器。有书架命中且涉及校园时联合检索，有书架命中且无校园信号时只用书架，无命中则查校园。 |
| 书架与校园联合查询 | 服务器交替选取商城和校园资料，最多返回五条。本机笔记另行展示。 |
| 只查校园公开资料 | 不使用书架，未购买商品也可以查询。 |

校园查询优先使用已有公开服务目录，其他问题经校园 RAG 检索和重排。商城注册不授予校内身份，只会引用标有 `access_level=public` 的知识库文档。现有 Wiki 分块默认是校内资料，仍需通过原校园助手按权限访问。页面用 L 标识本机笔记，M 标识商城资料，C 标识校园资料，展开可核对原文。记忆问答不写入校园助手对话历史和审计表。

### 可选的浏览器语义模型

在项目根目录执行一次下方命令，安装固定版本的 Transformers.js、ONNX Runtime Web 与量化中文 BGE 模型。脚本从 npm 和 Hugging Face 下载文件并校验 SHA-256，存放在 `data/market_model/`，不提交到 Git。Docker 部署时在构建镜像前执行，或将此目录挂载到容器内的 `/app/data/market_model/`。

```bash
python scripts/setup_market_model.py
```

刷新商城并勾选「本机语义检索」。首次加载约 45 MB，浏览器在 Web Worker 中计算 512 维向量，并按账号、记忆包版本和模型版本在 IndexedDB 缓存。检索结合关键词覆盖率与余弦相似度，无关键词命中时使用 0.46 的经验阈值。未安装模型或加载失败时仍可使用关键词。语义相似不保证资料能回答问题，请核对来源。

课堂演示可以用虚构笔记“自行车遗失后可前往保卫处登记。”，用“单车丢了找谁”测试语义匹配。再选“自动选择”，提问“自行车遗失怎么办？北洋园图书馆开放时间？”，检查书架和校园两类来源。停用该包再次提问，确认该笔记不再出现。

可选的双账号浏览器测试使用临时数据库和本地模型，不调用外部 AI。

```bash
python -m pip install playwright
python -m playwright install chromium
python -m pytest -q tests/browser_market.py
```

### 存储与模型边界

- 支持 UTF-8 TXT、Markdown、可提取文字的 PDF（最多 80 页）和 DOCX，限 5 MB、4 万字符。扫描件请先做 OCR。服务器临时解析文件，在商品记录中保存一份当前版本的结构化文本，可能包含全部原文。目录公开简介、价格、作者及作者选定的试读片段等信息。
- 买家浏览器用 IndexedDB 按账号保存记忆包和启用状态。共享电脑请使用不同浏览器配置文件，退出登录不会清空本机副本。已下载的明文可以复制，平台无法远程撤回。
- 默认按原文分段去重，用中文相邻双字和英文关键词在本机匹配最多五条记忆。商城资料需要联网，由后端复核授权后返回原文。
- 配置 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL` 后可分别勾选 AI 提炼和 AI 回答。前者把分段文本发给配置的模型并校验摘录是否出自原文，后者发送问题和所选片段。只上传有权分享的资料。此功能属于外部长期记忆，不修改模型权重。
- 本模块用于课程演示。公开运行前需限制注册、请求频率、上传体积及模型费用，隔离文件解析进程并使用 HTTPS。执行 `python -m pytest -q tests/test_market.py` 可单独验证商城接口。

## Campus RAG

A production-minded starter project for an **enterprise Agentic RAG** system following this backbone:

**Data governance & eval → Task recognition & clarification → Query enhancement & stepwise retrieval → Evidence governance & reranking → Stateful Hybrid Planner → Permission control & guarded tool execution → Result verification & audit loop**

## Tech stack

- **FastAPI** for the API layer
- **LangGraph** for stateful workflow orchestration
- **Chroma** for local persistent vector retrieval
- **PostgreSQL / SQLite (dev fallback)** for metadata, session state, and audit logs
- **OPA (Open Policy Agent)** for authorization decisions
- **Redis (optional)** for short-term session cache
- **Docker Compose** for local infra

## What is included

- FastAPI app with `/api/v1/healthz`, `/api/v1/query`, `/api/v1/graph`
- LangGraph workflow with explicit task state
- Query rewriting + multi-query retrieval
- Evidence scoring based on relevance, freshness, authority, and permission fit
- LLM planner loop: retrieve -> rerank -> plan -> optional retrieve_more -> rerank -> final action
- Guarded tool execution with OPA + local fallback
- Audit logging to SQLAlchemy DB
- Demo ingestion and offline evaluation scripts
- OPA sample Rego policy
- Simple tests for router/rewriter logic

## Quick start

```bash
cp .env.example .env
docker compose up -d postgres opa
python -m venv .venv
source .venv/bin/activate
pip install -e .
python scripts/seed_demo_data.py
uvicorn app.main:app --reload
```

To enable LLM multi-query rewriting later, fill the following in `.env`:

```bash
ENABLE_LLM_MULTI_QUERY=true
OPENAI_API_KEY=your_api_key
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-5-mini
```

To enable local `bge-reranker-v2-m3` reranking later, fill the following in `.env`:

```bash
ENABLE_MODEL_RERANKER=true
RERANKER_MODEL_NAME=BAAI/bge-reranker-v2-m3
RERANKER_TOP_N=20
RERANKER_MAX_LENGTH=512
# RERANKER_DEVICE=cuda
RERANKER_MODEL_WEIGHT=0.65
```

To enable the campus MCP tools for public info, drafts, and service links:

```bash
ENABLE_CAMPUS_MCP_TOOLS=true
CAMPUS_MCP_TRANSPORT=stdio
CAMPUS_MCP_SERVER_SCRIPT=mcp_servers/campus_assistant_server.py
```

Open:

- API docs: `http://localhost:8000/docs`
- Chat console: `http://localhost:8000/api/v1/chat`
- Debug console: `http://localhost:8000/api/v1/debug`
- OPA playground: `http://localhost:8181`
- Chroma persistence path: `./.chroma`

## Example request

```bash
curl -X POST http://localhost:8000/api/v1/query   -H 'Content-Type: application/json'   -d '{
    "query": "比较最新差旅制度和去年的FAQ里关于酒店报销上限是否一致",
    "session_id": "demo-session",
    "user": {
      "user_id": "u_001",
      "role": "employee",
      "department": "finance"
    }
  }'
```

## Campus data and access

The repository includes the service catalog and evaluation fixtures. Generated Wiki
pages, chunks, local databases, Chroma indexes and credentials stay on the host.
To build the campus index from a fresh checkout, run these commands from the root
with the project installed and access to the public Wiki.

```bash
python scripts/discover_tjubot_urls.py
python scripts/crawl_tjubot_pages.py
python scripts/parse_tjubot_pages.py
python scripts/build_tjubot_chunks.py
python scripts/ingest_tjubot_chunks.py
```

Use `student` or `staff` with department `campus` for the campus corpus. The finance
example uses `employee` with department `finance`. Internal documents require both
role and department membership. Public documents are readable by all roles.
The demo API accepts user identity and role from the request body. Authenticate users
and inject verified identity attributes at a trusted gateway before external deployment.

Use the same embedding model for ingestion and query. For offline smoke tests,
set `EMBEDDING_MODEL_NAME=deterministic` and use a separate `CHROMA_PATH`.
These vectors cannot measure semantic quality. Check logs for model load failures.

## Confirmation and session storage

Call `POST /api/v1/query` with a request such as the following.

```json
{
  "query": "帮我生成报修草稿，宿舍空调坏了",
  "session_id": "repair-demo",
  "user": {"user_id": "s01", "role": "student", "department": "campus"}
}
```

After reviewing the preview, send the same `session_id` and `user` plus the returned
`confirmation_id` to `POST /api/v1/confirm`. A new query in the same user session
supersedes the previous preview. Confirmation consumes the ID before execution
and checks policy again. If execution fails, request a fresh preview before retrying.
Repair drafts are available to students, staff, employees and managers. Ticket
drafts require a manager. Neither draft submits a real ticket.

Redis is optional. SQL stores the durable conversation history. New databases
have a unique constraint on `task_sessions(session_id, user_id)`. For existing
databases, check for duplicates and resolve them before adding the index.

```sql
SELECT session_id, user_id, COUNT(*) FROM task_sessions
GROUP BY session_id, user_id HAVING COUNT(*) > 1;
CREATE UNIQUE INDEX IF NOT EXISTS uq_task_sessions_session_user
ON task_sessions(session_id, user_id);
```

Run isolated tests with `pip install -e '.[dev]'` and `python -m pytest -q`.
The test suite uses temporary storage and disables external model calls.

## Formal eval and public data sync

Run the formal evaluation suite:

```bash
python scripts/run_formal_eval.py
```

Refresh public campus contacts and library info from official pages:

```bash
python scripts/sync_campus_public_data.py
```
