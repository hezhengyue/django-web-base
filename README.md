# django-web-base —— Django 双模式统一底座

当前封板版本：**v1.0.0**（2026-11-22）。

所有 Django 项目的标准模板。**同一份代码、同一套后台**，两种运行模式按 `.env` 的一个开关切换：

| 模式 | `STANDALONE` | 组成 | 适用 |
| --- | --- | --- | --- |
| Docker 全家桶 | `False` | Nginx + PostgreSQL + Redis + Celery/Beat + Gunicorn | 常规业务系统、多表后台 |
| 裸机便携 | `True` | 便携 Python 3.12 + SQLite(WAL) + WhiteNoise + Waitress | 单机/离线工具、无 Docker 环境 |

两种模式共用：Django Auth、SimpleUI、django-axes 防爆破、django-auditlog 审计、django-import-export Excel、任务中心。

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

## 2. 裸机便携模式

便携 Python **不进 Git**。把它解压到 `django/python3.12/`（目录里应有 `bin/python3.12`），脚本会自动识别该解释器。

```bash
# .env 中设置：
# STANDALONE=True
# USE_HTTPS=false        # 内网纯 HTTP；公网请配 HTTPS 并设 true
# HOSTS=10.1.0.90:8800   # 带端口时会自动写进 CSRF_TRUSTED_ORIGINS

./start.sh standalone:init   # 装依赖 + SQLite 迁移 + collectstatic + 管理员
./start.sh standalone:up     # Waitress 0.0.0.0:8800
./start.sh standalone:dev    # 调试用 runserver
./start.sh standalone:check  # django check
```

- 依赖见 `django/requirements-standalone.txt`：无 psycopg、无 django-redis，不装 PostgreSQL/Redis/Nginx。
- Celery 库保留以支持代码里的 `@shared_task`，但 broker 走 `memory://` 且任务同步执行，不需要 Redis。
- SQLite 开启 WAL + `busy_timeout=20000` + `transaction_mode=IMMEDIATE`；数据文件在 `django/data/db.sqlite3`。
- 静态文件由 WhiteNoise 托管（`collectstatic` 一次即可），SimpleUI 离线样式正常。
- 自定义 Logo 放 `django/static/img/logo.png`：`/static/img/logo.png` 在 Docker(Nginx) 与裸机(WhiteNoise) 下都能显示；`media/` 只留给业务上传文件。
- 没有反向代理时，**只读取 `REMOTE_ADDR`**，同时剥离 `X-Forwarded-For` / `X-Real-IP` / `X-Forwarded-Port`，防止 auditlog 记假 IP。
- 想用原生 HTTPS 又不装 Nginx：优先在 Nginx 后终止 SSL；若用 Gunicorn 直挂自签证书，**必须单进程多线程**（多 worker 会同时切割 `app.log`，SQLite 并发写入也不稳）：

  ```bash
  gunicorn config.wsgi:application --bind 0.0.0.0:8800 \
    --workers 1 --worker-class gthread --threads 8 \
    --certfile=cert.pem --keyfile=key.pem
  ```
  同时把 `.env` 的 `USE_HTTPS` 设为 `true`。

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
| `USE_HTTPS` | `not DEBUG` | 与 DEBUG 解耦；控制 Cookie Secure 与 CSRF origin |
| `HOSTS` | 空（自动含 localhost/127.0.0.1） | 支持 `host:port` 写法 |
| `EMAIL_ENABLED` | `False` | 关闭时用 console 后端，启动不依赖 SMTP |
| `STANDALONE_CACHE` | `locmem` | 裸机缓存：`locmem` / `file` |
| `DATA_DIR` | `django/data` | SQLite 与文件缓存目录 |
| `STANDALONE_HOST/PORT/THREADS` | `0.0.0.0/8800/8` | Waitress 监听参数 |
| `LOG_DIR/STATIC_ROOT/MEDIA_ROOT` | `django/{logs,staticfiles,media}` | compose 与裸机共用 |

## 5. 便携 Python 与 Git

- 便携 Python 约 **350MB / 4500 个文件**，由 `.gitignore` 的 `django/python3.12/` 和 `.dockerignore` 的 `python3.12/` 双重排除：既不会进 Git，也不会进 Docker 构建上下文。
- 提交仓库前可用 `git status --short` 确认没有 `python3.12/`、`data/`、`logs/`、`staticfiles/`、`nginx/ssl/` 等生成物。
- 新机器恢复：clone 仓库 → 放好便携 Python → `.env` 设 `STANDALONE=True` → `./start.sh standalone:init`。

## 6. 已内置的安全基线

- 生产环境拦截空/`django-insecure` 的 SECRET_KEY、`ALLOWED_HOSTS=*`、默认弱口令 `Postgres1234`/`Redis1234`。
- `job_detail` 加 `staff_member_required`；任务详情只在未结束状态轮询，避免 `location.reload()` 死循环。
- RealIPMiddleware 在 SecurityMiddleware 之后、Axes/Auditlog 之前：Docker 只信 Nginx 覆盖后的头，裸机剥离全部代理头；AxesMiddleware 按官方文档放在列表最后。
- UserResource 在 `before_import` 剔除全空行（django-import-export 4.4.6 没有 `SkipRow`），带隐藏空行的 Excel 不会再整批导入失败。
- Job 与 JobLog 管理页只读：禁止新增/编辑/删除，防止构造 POST 改任务/日志状态。
- Excel 导入新用户密码留空（或只敲空格）时自动设为不可用密码，只能由管理员重置。
- HTML 邮件对 `username`/`password` 做 `html.escape()`；测试不再硬编码个人邮箱。
- `/health/` 同时检查数据库连通性，失败返回 503。
