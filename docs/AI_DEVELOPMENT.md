# AI_DEVELOPMENT.md —— AI 开发规范

> 面向在本仓库（及其派生项目）写代码的 AI 编码助手。本文是"怎么干、不能干什么、交付什么"的约束；
> 契约以 `CONTRACT.md` / `scripts/contract_check.py` 为准，目录结构见 `PROJECT_STRUCTURE.md`，命名与安全规范见 `CODING_STANDARDS.md`，新模块接入见 `DJANGO_APP_GUIDE.md`。

## 1. 开始前：固定阅读顺序

1. `AGENTS.md`（根目录入口，只有红线与索引）
2. `CONTRACT.md`（机器可验证的强制项，冲突时以检查器为准）
3. `docs/PROJECT_STRUCTURE.md`（目录放什么、L0→L3 单向依赖）
4. `docs/DJANGO_APP_GUIDE.md`（Admin 优先决策顺序 + 新 App 接入铁律）
5. `docs/CODING_STANDARDS.md`（命名、数据安全、异步/邮件边界、能力复用对照）
6. `docs/AI_DEVELOPMENT.md`（本文，执行纪律）

开始改代码前先读真实代码：要改的文件、它依赖的模型/Admin/服务/测试。不要凭文件名或印象推断实现。

## 2. 架构红线（不允许）

| 禁止 | 必须 |
| --- | --- |
| 为 Django 已有能力重复造轮子：自建用户表/登录、自研 RBAC、自写 CRUD 列表与表单页、重复实现审计 | 用 Django Auth / Group / Permission / ORM / Forms / Migrations / Sessions / Messages / Admin |
| 为"统一 UI"重做一整套后台框架，或改写 Django Admin 整体外观 | 默认原生 Django Admin；主题/前端框架属方案变更，需用户明确批准后再做 |
| 业务 Model 直接继承原生 `admin.ModelAdmin`（只读历史类模型除外） | 继承 `audit.admin.AuditModelAdmin` 并设置 `audit_module`，由基类写统一审计 |
| 业务代码直接写 `AuditLog` 或导出自定义审计表 | 只调 `audit.services.audit_log()` |
| 业务代码里 `os.environ` / `os.getenv` | 配置项写进 `config/settings.py` 并同步 `.env.example` |
| 绕过 CSRF（`csrf_exempt`、`_dont_enforce_csrf_checks`） | 用 `CSRF_HEADER_NAME` 对齐前端，或走原生 CSRF |
| `django/` 内写裸 SQL、`.raw()`、`.extra()`、`RawSQL()` | 只用 Django ORM（内置豁免仅 `SELECT 1` 健康检查与 WAL `PRAGMA`） |
| 删除或简化已有业务功能、表结构、接口 | 只能按任务要求做增量修改，保留既有行为 |
| 为图省事新增第三方依赖，或悄悄升降依赖版本 | 依赖变更必须先说明"为什么官方/现有能力不够"，经用户确认后改 `django/requirements*.txt` 并锁版本 |
| 把业务 Handler 写进 `django/jobs/handlers/`、把业务模板放进 `django/templates/` | Handler 写在业务 App 的 `job_handlers.py`；模板放 `<app>/templates/<app>/` |
| 修改 `scripts/contract_check.py` 让检查通过 | 改代码去满足检查器；检查器本身是契约，改动需用户批准 |
| 在 git 管理的项目里新建 `*-backup`、`.bak`、`.patch` 等备份产物 | 用 git 提交/回滚；不留重复文件 |
| 输出或落盘真实凭据、密钥、密码、Cookie | 文档与代码只用占位符；凭据只在运行时环境变量里 |

## 3. 改动边界

- **只改与任务相关的文件**。顺手发现的问题记下来汇报，不擅自扩大范围。
- 用户说"检查/评估/先别动"时，只读不写；用户说"实现"时再动代码。
- 涉及方案取舍（换依赖、改架构、改 Admin 外观、改权限模型）先给方案与依据，等用户确认。
- 不主动 `git commit` / `git push`，除非用户明确要求。
- 不确定的第三方库行为，先查官方文档 / 发行说明 / 已安装源码，不猜测。

## 4. 复用底座现成能力（不要重复实现）

| 需求 | 用底座能力 | 不要 |
| --- | --- | --- |
| 认证 / 用户模型 | `accounts.User` + Django Auth | 自建用户表、自造 token 登录 |
| 用户组 / 权限 | Django `Group` / `Permission` / `has_perm()` / `is_staff` | 自造角色表、自写 RBAC |
| 列表/表单/批量/导出 | `ModelAdmin`、`@admin.action`、`ModelAdmin.get_urls()` | 自写 CRUD 页面 |
| 操作审计 | `audit.admin.AuditModelAdmin` + `audit.services.audit_log()` | 直写 `AuditLog`、引入第三方审计插件 |
| 可观测长任务 | `jobs` + `JobService.dispatch` + 业务 App 的 `job_handlers.py` | 自建任务表、daemon 线程 |
| 轻量异步 / 周期清理 | 业务 App 的 `tasks.py`（`@shared_task`） | 塞进 `jobs` |
| 底层发信 | `common.email.sender.send_email_message()` | 业务里直接拼 `send_mail` |
| 真实 IP | `common.middleware.RealIPMiddleware` / `common.utils.ip.get_client_ip` | 自己解析 `X-Forwarded-For` |
| 登录锁定响应 | `common.utils.axes.axes_lockout_response` | 自写 403 结构 |
| Admin 中文名 | `common.admin.rename` | 引入 SimpleUI 等第三方 Admin UI |

## 5. 修改流程（每一步都要做）

1. **读**：目标文件 + 依赖文件 + 相关测试；确认现状与用户描述是否一致。
2. **定方案**：按 `DJANGO_APP_GUIDE.md` 第 0 节的 Admin 优先顺序选最小改动方案。
3. **改**：只动必要文件；沿用现有风格；不写 `pass` / `TODO` 占位；异常带上下文记日志，不 `except: pass`。
4. **补测试**：新增行为要有对应测试；优先用真实 ORM / 真实 Admin `self.client` 路径，少用 Mock 伪造。
5. **验证**：真实执行下面命令，不跳过、不伪造结果。
6. **汇报**：按第 6 节格式交付。

## 6. 交付纪律

### 6.1 必须真实运行的验证

```bash
python scripts/contract_check.py . --strict               # 期望 0 FAIL / 0 WARN
python django/manage.py check                             # 期望 0 issues
python django/manage.py makemigrations --check --dry-run  # 期望 No changes detected
python django/manage.py test                              # 全部 PASS，记录实际用例数
```

裸机模式本地验证可加环境变量：`STANDALONE=True DEBUG=True SECRET_KEY=<本地测试值>`。
无法运行的检查（缺数据库、缺外部服务、没装依赖）要**如实写"未验证 + 原因"**，不能省略或说成通过。

### 6.2 汇报必须包含

- **改了什么**：文件清单 + 每个文件一句话说明。
- **为什么这么改**：对应哪条原则/契约/用户要求。
- **验证结果**：检查命令的真实结论（PASS 数量、测试总数、0 FAIL / 0 WARN 等）。
- **未验证 / 未覆盖项**：明确列出，不隐藏。
- **需要用户决定的事**：只列真正需要取舍的点，不替用户做决定。

### 6.3 结论措辞

- 说"通过"必须基于本次真实执行结果；没跑就写"未运行"。
- 不夸大覆盖范围：单测通过不等于浏览器端到端验证；静态检查通过不等于运行时正确。
- 失败就报失败与原因，不给"应该没问题"这种结论。