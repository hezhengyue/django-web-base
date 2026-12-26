# django-web-base —— Django 双模式统一底座

当前版本：**v3.0.0**（2026-11-24）。v1.x 为双模式底座与离线 wheel；v2 引入分层接入契约、本机反代真实 IP、JSON/HTML 双模 Axes 锁定、裸机任务线程化与任务日志增量接口；v2.1 移除 SimpleUI / django-import-export / django-auditlog，改用原生 Django Admin 与独立 `audit` app 统一审计；v2.2 修复审计事务/改密/M2M/日期边界与只追加绕过等硬 Bug，Nginx 升至 1.31.9 修复 HTTP/2 RCE，契约收紧 ORM raw/extra 与审计直写门禁；v2.3 修正 raw/extra 误报并补齐 RawSQL 属性链与审计链式删除检测，清理冗余索引与审计模块细节。

**v3.0.0 变更说明**：用户模块 `core` 更名为 `accounts`（AppConfig 为 `AccountsConfig`，`AUTH_USER_MODEL='accounts.User'`，表名 `accounts_user`），`django/` 下仍保持 `config/`、`accounts/`、`common/`、`audit/`、`jobs/` 的扁平原生布局，不引入 `apps/` 中间层或 DDD 多层结构。`INSTALLED_APPS` 改为 `DJANGO_APPS` / `THIRD_PARTY_APPS` / `BASE_APPS` / `BUSINESS_APPS` 四段式显式分组，自研 App 统一登记完整 `AppConfig` 路径；模块测试按职责拆分为 `accounts/tests.py`（用户与认证）与 `common/tests.py`（公共工具、中间件、健康检查、契约检查器等）；账户密码邮件组装逻辑迁入 `accounts/`，`common/email/` 只留底层发信能力；jobs 专属 Admin 模板归位到 `django/jobs/templates/`。契约升至 v3.0.0，第 1 层由 24 项增至 28 项（新增 config 无业务模块、自研 App 完整路径、jobs 模板归位、平台层不反向依赖业务四项门禁）。同时新增 `docs/` 工程规范体系与开发者/AI 协作必读索引。

所有 Django 项目的标准模板。**同一份代码、同一套后台**，两种运行模式按 `.env` 的一个开关切换：

| 模式 | `STANDALONE` | 组成 | 适用 |
| --- | --- | --- | --- |
| Docker 全家桶 | `False` | Nginx + PostgreSQL + Redis + Celery/Beat + Gunicorn | 常规业务系统、多表后台 |
| 裸机便携 | `True` | 便携 Python 3.12 + SQLite(WAL) + WhiteNoise + Waitress | 单机/离线工具、无 Docker 环境 |

两种模式共用：Django Auth、原生 Django Admin、django-axes 防爆破、独立 `audit` app 统一审计、任务中心。不引入第三方 Admin UI / 导入导出 / 审计插件。

派生项目按 [CONTRACT.md](CONTRACT.md) 的分层契约对齐，并用 `./start.sh contract:check` 自检；本模板自身登记为第 2 层标杆。前端接入约定见 [docs/FRONTEND.md](docs/FRONTEND.md)（底座不绑定技术栈，原生 Admin 为默认前端）。

## 开发者与 AI 协作必读规范索引

**开始任何业务开发、或让 AI 在本仓库写代码前，必须依次阅读以下五份文件**（根目录 `AGENTS.md` 是 AI 助手的速查入口）：

| 顺序 | 文档 | 解决什么问题 |
| --- | --- | --- |
| 1 | [CONTRACT.md](CONTRACT.md) | 机器可验证的强制契约（FAIL/WARN 与退出码），冲突时以检查器为准 |
| 2 | [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md) | 顶层与 `django/` 内各目录放什么，L0→L3 单向依赖 DAG |
| 3 | [docs/DJANGO_APP_GUIDE.md](docs/DJANGO_APP_GUIDE.md) | Admin 优先决策顺序、App 划分原则、渐进式内部结构、新 App 接入 6 条铁律 |
| 4 | [docs/CODING_STANDARDS.md](docs/CODING_STANDARDS.md) | 命名表与黑名单、数据与安全规范、异步/邮件边界、能力复用对照 |
| 5 | [docs/AI_DEVELOPMENT.md](docs/AI_DEVELOPMENT.md) | AI 编码助手开发规范：红线、改动边界、验证与交付纪律 |

前端接入另见 [docs/FRONTEND.md](docs/FRONTEND.md)。

---

## 1. Docker 模式（默认）

```bash
cp .env.example .env      # 必须修改 SECRET_KEY / 数据库密码 / HOSTS
./start.sh init           # 起服务 + 迁移 + collectstatic + 创建管理员
./start.sh up             # 日常启动（只跑 db/redis/web/nginx，4 个容器）
./start.sh async:up       # 需要异步/定时任务时才加 celery + celery-beat
./start.sh logs web
./start.sh down
```

说明：

- `db`、`redis` **不映射宿主机端口**；容器间走 `django-net`。本地调试确需连接时，在 `docker-compose.yml` 里只放开 `127.0.0.1:5432:5432` / `127.0.0.1:6379:6379`。
- 日志全部走 stdout，由 compose `json-file` 按 50MB × 5 轮转，避免多进程切割同一文件。
- Nginx 覆盖 `X-Forwarded-For` 为 `$remote_addr`，Django 只信任该头，防 IP 伪造绕过 Axes。
- `/media/` 由 Nginx 反代给 Django 鉴权视图（要求 staff），不再直接 `alias` 到磁盘；`/static/` 仍由 Nginx 提供。

## 2. 裸机便携模式

便携 Python **不进 Git**。推荐解压到 `runtime/python/`（确保 `runtime/python/bin/python3.12` 可执行）；旧路径 `django/python3.12/` 仍兼容。目录名不带版本号，升级 Python 时替换整个 `runtime/python/` 即可，解释器文件名 `python3.12` 不要改。

```bash
# .env 中设置：
# STANDALONE=True
# HOSTS=10.1.0.90:8800   # 带端口时会自动写进 CSRF_TRUSTED_ORIGINS

./start.sh standalone:init   # 装依赖 + SQLite 迁移 + collectstatic + 管理员
./start.sh standalone:up     # Waitress 0.0.0.0:8800
./start.sh standalone:dev    # 调试用 runserver
./start.sh standalone:check  # django check
```

> 模式归一化：`standalone:*` 命令会强制 `STANDALONE=True` 且默认按纯 HTTP 处理（忽略 `.env` 里残留的 `USE_HTTPS=true`），并把探测到的本机内网 IP 临时加入 `HOSTS`；Docker 生命周期命令（`up/init/update/dev*`）强制 `STANDALONE=False`，而 `migrate/shell` 等通用 Django 命令仍完全尊重 `.env`。裸机前面若已有 TLS 终止，显式设置 `STANDALONE_USE_HTTPS=true` 才会保留 Secure Cookie。

**项目根只读的部署**：`settings.py` 在 import 阶段对运行时目录只做 best-effort 创建（失败仅告警，不中断启动），真正的预建由 `standalone:init` 承担。若项目根归 root 只读、只有专属目录归服务用户可写，设置 `RUNTIME_DIR=/var/lib/xxx` 即可把 data/staticfiles/media/logs 统一重定向到该可写区；也可单独设置 `DATA_DIR` / `STATIC_ROOT` / `MEDIA_ROOT` / `LOG_DIR` / `CACHE_DIR`（单项优先级更高）。部署流程需先建好 `RUNTIME_DIR` 并 chown 给服务用户。

### 2.1 安装 / 新增 pip 包

裸机依赖统一写在 `django/requirements-standalone.txt`。**不要只在机器上直接 `pip install 包名`**，否则换机器或重建运行时会丢：

```bash
# 编辑 requirements-standalone.txt 追加包并锁版本，然后：
./start.sh standalone:install
```

`standalone:install` 会优先使用 `runtime/python/`（或旧路径）里的便携 Python；pip 被裁剪时自动用 `ensurepip` 恢复。

### 2.2 离线安装（目标机无外网）

先在联网机器下载 wheel：

```bash
./start.sh wheel:download
# 默认按目标 runtime 下载（Linux x86_64 / CPython 3.12）：
# --platform manylinux2014_x86_64 --python-version 3.12 --abi cp312 --only-binary=:all:
# 想按构建机当前平台下载时：WHEEL_PLATFORM=native ./start.sh wheel:download
```

把生成的 `wheelhouse/` 整个拷到目标机项目根目录，再执行：

```bash
./start.sh standalone:install
# 检测到 wheelhouse/*.whl 时自动：
# pip install --no-index --find-links wheelhouse -r requirements-standalone.txt
```

可用变量覆盖：`WHEEL_DIR`（默认 `wheelhouse`）、`WHEEL_PLATFORM`、`WHEEL_PYTHON`、`WHEEL_ABI`、`WHEEL_IMPL`。

- `wheel:download` 属于构建机操作，优先使用宿主机 `python3`/`python`，Windows 上也能直接跑，不会去执行目标机的 `runtime/python`。
- 所有依赖均提供 wheel，脚本一次性下载并解析依赖闭包；`wheelhouse` 的平台和 Python 版本必须与目标机一致。

- 依赖见 `django/requirements-standalone.txt`：无 psycopg、无 django-redis，不装 PostgreSQL/Redis/Nginx。
- Celery 库保留以支持代码里的 `@shared_task`，但 broker 走 `memory://` 且任务同步执行，不需要 Redis。
- SQLite 开启 WAL + `busy_timeout=20000` + `transaction_mode=IMMEDIATE`；数据文件在 `django/data/db.sqlite3`。
- 静态文件由 WhiteNoise 托管（`collectstatic` 一次即可），原生 Django Admin 样式正常。
- 自定义 Logo 放 `django/static/img/logo.png`：`/static/img/logo.png` 在 Docker(Nginx) 与裸机(WhiteNoise) 下都能显示。
- **上传文件下载**：`/media/<path>` 统一走 Django 鉴权视图（要求 staff），匿名/非 staff 跳 admin 登录。Docker 下 Nginx 也把 `/media/` 反代给 Django，不再裸奔；Django 的 `safe_join` 会拦截 `../` 穿越。
- 没有反向代理时，**只读取 `REMOTE_ADDR`**，同时剥离 `X-Forwarded-For` / `X-Real-IP` / `X-Forwarded-Port`，防止审计记录假 IP。
- 裸机 Waitress 本身不提供 TLS。公网部署请在前面放反代/负载均衡终止 SSL，并设置 `STANDALONE_USE_HTTPS=true`；不要直接把 Waitress 暴露到公网 HTTP。

## 3. 开发模式（Docker 基础设施 + 本地 `.venv`）

```bash
./start.sh dev        # docker 起 db/redis，本地 .venv 跑 Django + Celery 热重载
./start.sh migrate
./start.sh makemigrations
```

## 4. 关键环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `STANDALONE` | `False` | 双模式总开关 |
| `USE_HTTPS` | `not DEBUG` | 与 DEBUG 解耦；控制 Cookie Secure 与 CSRF origin。裸机命令默认按 HTTP 处理 |
| `STANDALONE_USE_HTTPS` | `false` | 裸机前置 TLS 终止时设为 `true`，否则 `standalone:*` 会忽略 `USE_HTTPS=true` |
| `TRUST_LOCAL_PROXY` | 跟随 `STANDALONE_USE_HTTPS` | 裸机前置本机反代时识别 `X-Forwarded-Proto` 并只从回环地址的 `X-Forwarded-For` 取真实 IP；直连保持 false |
| `X_FRAME_OPTIONS` | `DENY` | 原生 Admin 不使用 iframe，恢复 Django 默认严格策略；派生项目确有内嵌页面时可覆盖 |
| `CSRF_HEADER_NAME` | `HTTP_X_CSRFTOKEN` | 既有前端传 `X-CSRF-Token` 时改这里即可零改代码对齐 |
| `SESSION_COOKIE_AGE` | `1200` | 会话时长（秒） |
| `MAX_UPLOAD_MB` | `50` | 单次上传上限，同时作用于 `DATA_UPLOAD_MAX_MEMORY_SIZE` 与 `FILE_UPLOAD_MAX_MEMORY_SIZE` |
| `HOSTS` | 空（自动含 localhost/127.0.0.1） | 支持 `host:port` 写法 |
| `EMAIL_ENABLED` | `False` | 关闭时用 console 后端，启动不依赖 SMTP |
| `STANDALONE_CACHE` | `locmem` | 裸机缓存：`locmem` / `file` |
| `RUNTIME_DIR` | 空 | 运行时目录统一可写区；设置后 `*DIR` 未指定的目录自动落到其下 |
| `DATA_DIR` | `django/data` | SQLite 与文件缓存目录；单项优先级高于 `RUNTIME_DIR` |
| `STANDALONE_HOST/PORT/THREADS` | `0.0.0.0/8800/8` | Waitress 监听参数；前置本机反代时建议把 HOST 设 `127.0.0.1`，避免外部直连伪造代理头 |
| `POSTGRES_HOST` / `POSTGRES_PORT` | `db` / `5432` | Docker 模式数据库地址；用外部独立库/云 RDS 时改这里，不用改 settings.py |
| `REDIS_HOST` / `REDIS_PORT` | `redis` / `6379` | Docker 模式缓存/队列地址；外部 Redis 实例同理 |
| `LOG_DIR/STATIC_ROOT/MEDIA_ROOT/CACHE_DIR` | `django/{logs,staticfiles,media,data/cache}` | compose 与裸机共用 |
| `AXES_FAILURE_LIMIT` / `AXES_COOLOFF_MINUTES` | `5` / `60` | 登录失败锁定阈值与冷却分钟数 |
| `AUDIT_RETENTION_DAYS` | `180` | 审计日志保留天数，供 `audit.tasks.clean_old_audit_logs` 使用 |
| `WHEEL_DIR` | `wheelhouse` | `wheel:download` 输出目录，也是离线安装来源 |
| `WHEEL_PLATFORM` | `manylinux2014_x86_64` | 目标平台；`native` 表示按构建机当前平台 |
| `WHEEL_PYTHON` / `WHEEL_ABI` | `3.12` / `cp312` | 跨平台下载的目标版本 |

## 5. 便携 Python 与 Git

- 便携 Python 约 **350MB / 4500 个文件**，放在 `runtime/python/`（旧路径 `django/python3.12/` 兼容）。`.gitignore` 排除 `runtime/python/` 与 `django/python3.12/`；运行时不进 Git，也不再进入 `django/` 的 Docker 构建上下文。
- `wheelhouse/` 同样忽略；离线部署时随包拷贝即可。
- 提交仓库前可用 `git status --short` 确认没有 `runtime/python/`、`wheelhouse/`、`data/`、`logs/`、`staticfiles/`、`nginx/ssl/` 等生成物。
- 新机器恢复：clone 仓库 → 放好 `runtime/python/` → `.env` 设 `STANDALONE=True` → `./start.sh standalone:init`。

## 6. 已内置的安全基线

- 生产环境拦截空/`django-insecure` 的 SECRET_KEY、`ALLOWED_HOSTS=*`、默认弱口令 `Postgres1234`/`Redis1234`。
- `job_detail` 加 `staff_member_required`；任务详情只在未结束状态轮询，避免 `location.reload()` 死循环。
- RealIPMiddleware 在 SecurityMiddleware 之后、AuditContextMiddleware 与 Axes 之前：Docker 只信 Nginx 覆盖后的头；裸机直连剥离全部代理头（含 `X-Forwarded-Proto`），裸机 + 本机反代（`TRUST_LOCAL_PROXY=true`）仅从回环地址取 `X-Forwarded-For` 最右侧合法值；AxesMiddleware 按官方文档放在列表最后。业务统一用 `common.utils.ip.get_client_ip(request)`，不要另写 `client_ip()`。本机反代时建议 `STANDALONE_HOST=127.0.0.1`，避免外部直连端口伪造 https 标记。
- Axes 锁定响应由 `common.utils.axes.axes_lockout_response` 同时支持 admin HTML 与 `/api/` / JSON 请求的 403 JSON；`django/` 内禁止 `csrf_exempt` 与 `_dont_enforce_csrf_checks`（契约门禁）。
- `django/` 内禁止业务裸 SQL（AST 判定，仅内置豁免健康检查 `SELECT 1` 与 WAL `PRAGMA`）；特权/守护脚本放 `django/` 之外并在 `.contract.json` 的 `external_boundaries` 登记。
- Job 与 JobLog 管理页只读：禁止新增/编辑/删除，防止构造 POST 改任务/日志状态。
- HTML 邮件对 `username`/`password` 做 `html.escape()`；测试不再硬编码个人邮箱。
- `/health/` 同时检查数据库连通性，失败返回 503。

## 7. 接入契约（给派生项目）

[CONTRACT.md](CONTRACT.md) 定义 v3.0.0 三层契约：**第 1 层底座强制统一**（标准目录结构、Auth/`accounts.User`、原生 Admin/独立 audit app/Axes、中间件顺序、CSRF、ORM、零业务裸 SQL，外加 config 无业务模块 / 自研 App 完整路径 / jobs 模板归位 / 平台不反向依赖业务四项，共 28 项，FAIL 即退出码 1），**第 2 层底座可选能力**（jobs / 双模式 / 测试，软报告；`csrf_exempt` 记 WARN），**第 3 层外部系统边界**（特权/守护脚本必须在 `django/` 外并逐项登记）。判定规则：新项目从第 2 层起步，存在特权/守护组件的项目走第 3 层，第 1 层零例外。

```bash
./start.sh contract:check                  # 检查当前项目
./start.sh contract:check /path/to/proj    # 检查指定项目
./start.sh contract:check --json           # 机器可读
./start.sh contract:check --strict         # WARN 也算失败
```

检查器纯 AST 读源码，不 import settings、不要求目标机装齐依赖；裸 SQL 与 CSRF 绕过都用 AST 判定，测试文件里的 SQL 字符串不会被误报。项目根 `.contract.json` 声明 `contract` 版本、`tier`、`role`、`notes` 与 `external_boundaries`；本模板已登记为 `v3.0.0 / tier 2 / reference`。v1 的 `raw_sql_allowlist` 已取消，`SELECT 1` 与 `PRAGMA` 由检查器内置豁免。新增或收紧检查项会升契约版本，已登记项目不会被静默判为不合规。

### 7.1 任务中心接口（派生项目直接复用）

```bash
JobService.create(job_type, name, payload)   # 统一创建任务
JobService.dispatch(job)                     # 事务提交后派发：Docker 走 Celery；裸机走有界 ThreadPoolExecutor（非 daemon）
GET /jobs/<id>/                              # staff：进度详情，含 started_at/finished_at/updated_at
GET /jobs/<id>/logs/?after_id=<int>&limit=500  # staff：增量拉取，上限 2000，响应带 has_more
```

派发用 `transaction.on_commit` 包裹，避免 Worker 在 `create()` 提交前读不到 Job；裸机用有界 `ThreadPoolExecutor`（`JOBS_MAX_WORKERS`，默认 2）替代无限 daemon 线程，减少并发写 SQLite 的锁冲突；`execute_job()` 用条件更新把 pending 抢成 running，重复派发直接跳过；进程异常中断遗留的 running 僵尸任务用 `python manage.py jobs_recover`（支持 `--dry-run` / `--older-than-minutes`）标记失败。线程内显式 `close_old_connections()` 且异常只记日志；单测可用 `JOBS_SYNC_IN_TESTS=true` 让 `dispatch` 同步执行。

派生项目要加自己的任务处理器，在自己的 `AppConfig.ready()` 里调 `from jobs.handlers.registry import register_handler; register_handler('my_type', MyHandler)` 即可，不用改母版的 `registry.py`。

### 7.2 统一审计接口（独立 audit app）

审计是独立 Django App `django/audit/`，不放在 `common` 里；业务代码只调 `audit_log()`，不直接写 `AuditLog`。三个维度职责分开：

- `event_type`：强约束事件分类，仅 `business`（业务操作，默认）、`security`（安全事件）、`system`（系统事件）；`AuditEventType` 枚举 + 数据库 CHECK + 复合索引兜底。
- `module`：归属业务模块名（如 `用户管理`、`认证`、`审计`、`任务中心`），不再用模块名代替事件分类。
- `action`：标准纯动词，不带模块前缀（`export` / `expire`，不写 `audit.export`）；`AuditAction` 只是推荐常量，业务可自定义扩展动词。

```python
from audit.models import AuditAction, AuditEventType
from audit.services import audit_log

audit_log(
    request=request,             # 优先传 request，自动取操作人、真实 IP、request_id
    action=AuditAction.UPDATE,
    event_type=AuditEventType.BUSINESS,  # 可省略，默认 business
    module='用户管理',
    instance=user,               # 自动拆出 object_type / object_id / object_repr
    changes={'phone': {'old': '138...', 'new': '139...'}},
    message='修改用户手机号',
)
```

推荐动作表（常量定义在 `audit.models.AuditAction`，非封闭校验）：

| event_type | action | 说明 |
| --- | --- | --- |
| `business` | `create` / `update` / `delete` / `bulk_delete` | Admin 自动审计与业务增删改 |
| `security` | `login` / `logout` / `login_failed` / `lockout` / `password_change` / `permission_change` / `export` | 认证安全信号、权限变更、审计导出 |
| `system` | `expire` | 审计清理自留痕（`module='审计'`） |
| `business` / `system` | `execute` | 任务执行、命令执行等业务或系统动作 |

使用约定（无需额外代码拦截，按规范写即可）：

1. `message` 只写操作描述，不得拼接密码、Token、Secret 等凭据明文；
2. 业务模型的 `__str__()` 不得返回敏感凭据，因为它会被提取进 `object_repr`；
3. 修改用户密码必须走 `set_password()` + `save()`，禁止用 `QuerySet.update(password=...)` 绕过 `pre_save`/`post_save` 信号审计。

- 模型 `AuditLog`：UUID 主键、操作人外键（可空）+ `actor_name` 快照、`created_at`、`event_type`、`action`、`module`、对象三元组、`remote_addr`、`request_id`、`changes`/`extra` JSONField；复合索引 `(event_type, created_at)`、`(action, created_at)`、`(module, created_at)`、`(object_type, object_id, created_at)`，CHECK 约束 `audit_event_type_valid`。
- 只追加：`AuditLogQuerySet` 拦 `update/bulk_update/bulk_create(update_conflicts)/delete`，`AuditLog.save()` 强制 INSERT、实例 `delete()` 抛 `AuditLogImmutable`；唯一删除通道 `expire_audit_logs()` 走底层删除并写 `(system, 审计, expire)` 自留痕，`expirable(before)` 只豁免这一三元组，业务自己的 `expire` 记录照常清理。
- 写入兜底：`audit_log()` 在独立 savepoint 中写库，失败只记运行日志并返回 `None`，不会让外层 `transaction.atomic()` 变成 aborted；不接 `**kwargs`，拼错参数名直接报错；`event_type` 传 `None`/空串静默取默认值，非法值告警后降级为 `business`，且不再往 `extra` 里重复写一份。
- 敏感字段统一脱敏：`password/token/secret/cookie/session/csrf/authorization/api_key/private_key/credential/jwt/salt` 等键的值写成 `***`；`sanitize_value` 限制递归深度与条目数，`NaN`/`Infinity` 转字符串避免 JSONB 拒绝写入，绝不记录凭据明文。
- 查询与导出：`build_audit_queryset()` 返回未切片 QuerySet（可继续 filter/分页），`query_audit_logs(limit=200)` 为带上限的便捷入口，两者都支持 `event_type` 过滤；`export_audit_csv()` 流式导出（BOM + 本地时区 + `=+-@` 公式注入中和 + 50000 行上限 + `事件分类` 列），带 `request` 时记一条 `(security, 审计, export)` 自留痕并排除自身。
- `AuditContextMiddleware` 生成/透传 `X-Request-ID`（清洗后写入响应头），用 `ContextVar` 提供请求上下文；**仅支持 WSGI**（Waitress），ASGI 需改写为 `@sync_and_async_middleware`。
- Admin 自动审计：业务 ModelAdmin 继承 `audit.admin.AuditModelAdmin` 即自动记 create/update/delete/bulk_delete；修改时按标量权限字段拆成 `update/business` 与 `permission_change/security`（权限新旧值完整留在 `changes`），M2M 权限组与普通关联分别记 security/business；`password_change` 由 `audit/signals.py` 的 `pre_save` 监听密码哈希变化（覆盖管理员改他人、本人自助改、代码 `set_password` 三条路径）。`accounts.UserAdmin` 已设 `audit_module = '用户管理'`。
- 审计后台 `AuditLogAdmin` 只读，`event_type` 同时出现在 `list_display` 与 `list_filter`，提供分页与 CSV 导出 action，禁止新增/修改/删除历史。
- 登录、退出、登录失败、Axes 账号锁定由 `audit/signals.py` 自动记为 `(security, 认证, 标准动作)`（可用 `AUDIT_CAPTURE_EVENTS` 按事件关闭避免双写）；清理任务 `audit.tasks.clean_old_audit_logs` 默认不进 Beat，按 `AUDIT_RETENTION_DAYS` 显式触发，另有 `python manage.py audit_purge --days N --dry-run`。

验收（**必须带 app 标签**，否则 Django 在项目根只发现 0 个测试，属于假通过）：

```bash
python3 django/manage.py test accounts common jobs audit
python3 scripts/contract_check.py . --strict   # 期望 0 FAIL / 0 WARN
```
