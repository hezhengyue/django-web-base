# AGENTS.md —— AI 编码助手入口

在本仓库写代码前，按顺序读：

1. `CONTRACT.md`（契约；与检查器冲突时以 `scripts/contract_check.py` 为准）
2. `docs/PROJECT_STRUCTURE.md`（目录与分层）
3. `docs/DJANGO_APP_GUIDE.md`（Admin 优先决策顺序 + 新 App 接入铁律）
4. `docs/CODING_STANDARDS.md`（命名、数据安全、能力复用）
5. `docs/AI_DEVELOPMENT.md`（AI 开发规范全文）

最高优先级红线（详见 `docs/AI_DEVELOPMENT.md` 第 2 节）：

- **Django 原生优先、Admin 优先**：`ModelAdmin` 能做的，不另写 CRUD 页面；不自研 RBAC、用户表、会话。
- 业务 ModelAdmin 继承 `audit.admin.AuditModelAdmin`；审计只走 `audit.services.audit_log()`。
- 不擅自新增或升降第三方依赖；不改 Django Admin 整体外观。
- 不写裸 SQL、不绕过 CSRF、不在业务代码读 `os.environ`、不删除已有业务功能。
- 只改与任务相关的文件；不主动 `git commit` / `git push`。
- 交付前真实运行：`contract_check.py --strict`、`manage.py check`、`makemigrations --check --dry-run`、`manage.py test`，并如实汇报结果与未验证项。