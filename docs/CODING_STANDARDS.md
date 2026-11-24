# CODING_STANDARDS.md —— 开发与命名规范

> 面向人类与 AI 协作的可执行约定。机器强制项见 `CONTRACT.md`，目录/App 规范见 `PROJECT_STRUCTURE.md`、`DJANGO_APP_GUIDE.md`。

## 1. 命名规范

| 对象 | 规则 | ✅ 正例 | ❌ 反例 |
| --- | --- | --- | --- |
| Git 仓库 | kebab-case | `django-web-base` | `django_web_base` |
| Django App | 小写领域名（单词，不用下划线） | `accounts`、`assets`、`inventory` | `user_app`、`AssetMgmt` |
| Python 文件 | snake_case | `job_service.py`、`real_ip.py` | `JobService.py` |
| 类 | PascalCase | `AccountsConfig`、`ImportAssetHandler` | `accountsConfig` |
| Django 模型 | 单数名词 | `Job`、`JobLog`、`AuditLog` | `Jobs`、`job_log` |
| AppConfig | `<Name>Config` | `AccountsConfig`、`JobsConfig` | `CoreConfig`（v3 已移除） |
| 环境变量 | UPPER_SNAKE_CASE | `AUDIT_RETENTION_DAYS` | `auditRetentionDays` |
| Shell 脚本 | snake_case | `contract_check.py`、`start.sh` | `check-contract.sh` |
| URL 名称 | 带命名空间 | `assets:asset_detail` | `asset_detail` |

**模糊命名黑名单**：`app1`、`app2`、`misc`、`business`、`common2`、`utils2`、`temp`、`test1`、`foo`、`bar`。禁止用序号或"通用"当领域名；确有通用能力请说明职责边界后放 `common/`。

## 2. 数据与安全规范

- **强制 ORM**：数据访问只用 Django ORM。契约 AST 门禁禁止 `sqlite3/pymysql/... .connect()`、`cursor.execute` 裸 SQL、`.raw()` / `.extra()` / `RawSQL()`；内置豁免仅 `config/urls.py` 的 `SELECT 1` 健康检查与 `common/apps.py` 的 `PRAGMA` 初始化。
  ```python
  # ✅ Job.objects.filter(status='pending').order_by('id')[:10]
  # ❌ cursor.execute('SELECT * FROM jobs WHERE status = %s', [status])
  ```
- **写服务事务**：涉及多表写入 / 状态机变更的 `services.py` 方法必须 `@transaction.atomic`；审计写入已有独立 savepoint 兜底，不要自己再包一层吞异常。
- **模型约束**：每个模型必须定义 `verbose_name` / `verbose_name_plural`；高频过滤字段加 `db_index=True` 或 `Meta.indexes`；`__str__()` 不得返回密码/Token 等凭据。
- **异常与日志**：捕获异常必须带上下文记日志（`logger.error('... %s', value, exc_info=True)`），禁止 `except: pass`；用户可见错误用中文，不泄露堆栈与绝对路径。
- **敏感信息**：审计的 `message` 不拼密码/Token/Cookie；`audit.utils.sanitize_value` 统一脱敏；改密必须 `set_password()` + `save()`，禁用 `QuerySet.update(password=...)`。
- **特权边界**：`sudo` / systemd / 防火墙 / 守护进程钩子等特权操作必须外置到 `django/` 之外（推荐 `system/`），并在 `.contract.json` 的 `external_boundaries` 逐项登记；Web 进程不做特权操作。
- **CSRF**：禁止 `csrf_exempt` 与 `_dont_enforce_csrf_checks`；前端 header 不同名时改 `CSRF_HEADER_NAME`，不改后端校验。

## 3. 异步任务与邮件发信边界（防误删、防重复造轮子）

| 场景 | 落点 | 说明 |
| --- | --- | --- |
| 可观测 / 可重试 / 要留进度与日志的业务任务 | `jobs` + `<app>/job_handlers.py` | 用 `JobService.create/dispatch`；Handler 在业务 App 的 `ready()` 注册；`jobs/tasks.py` 只是 Celery 薄包装 |
| 轻量系统级异步 / 周期清理 | 普通 `tasks.py`（如 `audit/tasks.py`、`accounts/tasks.py`） | `@shared_task` 由 `autodiscover_tasks()` 自动发现；不要塞进 jobs |
| 底层发信能力 | `common/email/sender.py` | 只封装 `send_mail`，**不含任何业务文案与模型语义** |
| 账户密码邮件业务 | `accounts/emails.py` + `accounts/tasks.py` | 组装"临时密码"文案与投递；`common/email/` 不再放业务邮件 |

注意：`config/celery.py` 的 `app.autodiscover_tasks()` 会扫描每个已安装 App 的 `tasks.py`。v3.0 已确认原 `common/tasks/__init__.py` 只有注释、不是桥接导出，故随 `common/tasks/` 一并删除；新增任务放对应 App 的 `tasks.py` 即可被发现。`jobs/handlers/mail.py` 是任务中心**示例 Handler**（模拟进度 + 测试邮件），与 `accounts/tasks.py` 的账户密码邮件职责不同，不是重复实现。

## 4. 模板能力复用对照表

| 需求 | 用底座现成能力 | 禁止 |
| --- | --- | --- |
| 认证 / 登录跳转 / 用户模型 | `accounts`（`AUTH_USER_MODEL='accounts.User'`） | 自建用户表、自造 token 登录 |
| 审计留痕 / 导出 / 脱敏 | `audit.services.audit_log()`、只读 `AuditLogAdmin` | 业务直写 `AuditLog`、引入第三方审计插件 |
| 可观测长任务 / 进度日志 / 重试 | `jobs` + `JobService.dispatch` | 自建任务表、无限 daemon 线程 |
| 底层发信 | `common.email.sender.send_email_message()` | 业务代码直接调 `send_mail` 拼通用邮件 |
| 真实 IP | `common.middleware.RealIPMiddleware` / `common.utils.ip.get_client_ip` | 自己解析 `X-Forwarded-For`、自写 `client_ip()` |
| Axes 锁定响应 | `common.utils.axes.axes_lockout_response` | 自写 403 JSON 结构 |
| Admin 外观 | 原生 Django Admin + `common.admin.rename` | SimpleUI 等第三方 Admin UI |

## 5. 开发闭环

```bash
python scripts/contract_check.py . --strict              # 0 FAIL / 0 WARN
python django/manage.py makemigrations --check --dry-run # 无待生成迁移
python django/manage.py check                            # 0 issues
python django/manage.py test accounts common jobs audit # 全部 PASS（必须带 app 标签）
```
