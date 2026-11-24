# PROJECT_STRUCTURE.md —— 目录与分层依赖规范

> 面向人类与 AI 协作。**先读本文再写代码**。机器可验证的强制项以根目录 `CONTRACT.md` / `scripts/contract_check.py` 为准。

## 1. 顶层目录

| 目录 | 放什么 | 严禁放什么 |
| --- | --- | --- |
| `django/` | 唯一的 Django 源码根目录（扁平原生结构） | 平铺到项目根；自建 `apps/` 中间层；`domain/` `application/` `infrastructure/` 等多层 DDD 目录 |
| `scripts/` | 部署/运维 Shell 与契约检查器，文件名 snake_case | 业务逻辑、Django App 代码 |
| `nginx/` `runtime/` | 反代配置、便携 Python（不进 Git） | 业务源码 |
| `docs/` | 面向人的规范与接入约定（`FRONTEND.md` 等） | 运行时生成物 |
| 根目录 | `README.md`、`CONTRACT.md`、`.contract.json`、`.env.example`、`start.sh` | 随手新建的临时脚本/说明文件 |

## 2. `django/` 内部布局

| 目录 | 放什么 | 严禁放什么 |
| --- | --- | --- |
| `config/` | 项目装配：`settings.py` / `urls.py` / `wsgi.py` / `asgi.py` / `celery.py` | `models.py`、`services.py`、View、Admin 注册、业务逻辑（契约 FAIL） |
| `accounts/` | 用户模型、登录跳转、账户密码邮件（`emails.py` / `tasks.py`）、用户 Admin | 与账户无关的业务表 |
| `common/` | 与业务无关的底层能力：真实 IP、Axes 响应、底层发信 `email/sender.py`、Admin 重命名、通用工具 | 任何业务 App 的 import、业务表、业务文案（如"您的初始密码"） |
| `audit/` | 独立审计 App：模型、`audit_log()` 唯一入口、信号、Admin、清理任务 | 把审计塞进 `common/`；业务代码直写 `AuditLog` |
| `jobs/` | 可观测任务中心：Job/JobLog、registry、`JobService.dispatch`、示例 Handler、自身模板 | 具体业务 Handler（必须写在业务 App 的 `job_handlers.py` 里） |
| `templates/` | **仅**全局公共模板或覆写 Django/第三方 Admin 的模板 | 业务专属模板（放 `<app>/templates/<app>/`） |
| `static/` | 全局静态资源（如 logo.png） | 业务专属静态文件（放 `<app>/static/<app>/`） |

其他约定：`manage.py`、`requirements*.txt`、`Dockerfile` 保持在 `django/` 根；迁移文件只在各 App 的 `migrations/`。

## 3. 单向依赖层级（DAG，严禁反向与循环）

```
L0 config  ──装配──>  L1 common  ──>  L2 accounts / audit / jobs  ──>  L3 业务 App
                                                                   (assets/inventory/...)
```

| 层 | 成员 | 可以依赖 | 严禁 |
| --- | --- | --- | --- |
| **L0 配置层** | `config` | 标准库、第三方库、Django 核心 | Model / View / 业务 Service / Admin 注册；反向 import 任何 App 的业务模块 |
| **L1 基础设施层** | `common` | 标准库、第三方库、Django 核心 | import 任何业务 App；建业务表；写业务文案 |
| **L2 平台能力层** | `accounts`、`audit`、`jobs` | L1 + `settings.AUTH_USER_MODEL` | 硬编码 import 业务 App；把业务 Handler 塞进 `jobs/handlers/` |
| **L3 业务领域层** | 后续新增的业务 App | L1 / L2 | 业务 App 之间直接 import 对方模型或循环依赖 |

关键原则：**业务向平台注册，平台不导入业务**。例如任务 Handler 由业务 App 在 `ready()` 里调用 `jobs.handlers.registry.register_handler()`，而不是 `jobs` 去 import 业务模块。

## 4. 依赖检查

契约检查器已覆盖以下结构红线（`scripts/contract_check.py`，第 1 层 FAIL）：

- `config/` 下出现 `models.py` / `services.py` → `config_no_business_modules`
- `BASE_APPS` / `BUSINESS_APPS` 用裸标签而非完整 `AppConfig` 路径 → `self_app_config_paths`
- jobs 专属模板留在全局 `django/templates/admin/jobs/` → `jobs_admin_template_home`
- `common/` / `audit/` / `jobs/` 反向 import 业务 App → `no_reverse_business_import`

其余软约定（如"common 不含业务文案"）靠 Code Review 与本文约定，不升契约版本。

## 5. 正反例

```python
# ✅ 正确：平台层只依赖 settings.AUTH_USER_MODEL，不 import 具体业务 App
@receiver(pre_save, sender=settings.AUTH_USER_MODEL)
def on_password_change(sender, instance, **kwargs): ...

# ❌ 错误：平台层硬编码业务 App（契约 no_reverse_business_import 会拦）
from assets.models import Asset  # 出现在 common/ 或 audit/ 或 jobs/ 中即违规
```

```text
✅ django/jobs/templates/admin/jobs/job/change_form.html   # 归位
❌ django/templates/admin/jobs/job/change_form.html         # 全局目录残留，契约 FAIL
```
