# django-web-base 接入契约 v1

凡从本模板派生的 Django 项目，均按本文件对齐。`./start.sh contract:check` 是它的机器可读形式；文档与检查器输出不一致时，以检查器为准。

**判定规则**：新项目从第 2 层起步；已有成熟业务核心且前端不能动的项目走第 3 层「承载模式」；第 1 层没有任何项目可以豁免。

## 分层总览

| 层 | 定位 | 检查语义 |
| --- | --- | --- |
| 第 1 层 强制统一 | Auth/Axes、WSGI 入口、安全中间件、契约登记 | 不达标即 FAIL，退出码 1 |
| 第 2 层 红利 | ORM、auditlog、admin、双模式、测试 | 软报告，只列「已用/未用」 |
| 第 3 层 例外 | 领域内核、前端契约、裸 SQL | 软报告，标注清楚即合规 |

## 第 1 层 · 强制统一（零例外）

| 编号 | 约束 | 机器判定 |
| --- | --- | --- |
| `entry_wsgi` | 统一入口 `config.wsgi:application` | `django/config/wsgi.py` 存在、可解析，模块级定义 `application = get_wsgi_application()` |
| `settings_parse` | 配置可被静态解析 | `django/config/settings.py` 存在且 AST 可解析 |
| `auth_app` / `auth_middleware` | Django Auth 是唯一认证体系 | `django.contrib.auth` 在 INSTALLED_APPS，`AuthenticationMiddleware` 在 MIDDLEWARE |
| `axes_app` / `axes_middleware` / `axes_backend` | 防爆破三件套齐全 | `axes`、`AxesMiddleware`、`AxesStandaloneBackend` 三处均在位 |
| `security_middleware` | 安全中间件不摘除 | `SecurityMiddleware` 与 `CsrfViewMiddleware` 在 MIDDLEWARE |
| `login_url` | 登录跳转显式声明 | settings 模块级显式给 `LOGIN_URL` 赋值 |
| `secret_key_literal` | 密钥不硬编码 | settings 中不得出现 `SECRET_KEY = 'django-insecure...'` 字面量赋值，也不得缺失 `SECRET_KEY` |
| `contract_marker` | 契约登记 | 项目根 `.contract.json` 合法，`contract` 等于本文件版本，`tier` 属于 1/2/3 |

自己写登录、自己起 server、改 WSGI 入口路径 —— 一律不合规。

检查器只读源码、不 import settings，因此不会触发目录创建或环境变量校验；目标机即使还没装齐 Django 依赖也能跑。

## 第 2 层 · 红利层（新项目默认启用）

检查器只报告「已用/未用」，不拦截交付：`admin_app`、`auditlog_app`、`auditlog_middleware`、`orm_models`、`migrations`、`dual_mode`、`tests`。

新项目应从第 2 层起步：保留 base 的 models / migrations / admin / auditlog，直接沿用双模式开关与测试骨架。已有项目未启用只记 INFO，不算欠债。

## 第 3 层 · 例外层（承载模式）

允许保留自有领域内核与前端契约，但必须签三条约束：

1. **标注而非重构**：在 `.contract.json` 的 `notes` 写明业务数据由谁管理、未走哪条底座能力、风险是什么。写清楚即合规，不要求把裸 SQL 收口到 repository 层。声明 `tier: 3` 却留空 `notes` 会记 WARN。
2. **裸 SQL 登记**：`sqlite3.connect` / `pymysql.connect` / `cursor.execute` 等直接数据库调用，只允许出现在 `.contract.json` 的 `raw_sql_allowlist` 列出的文件中（相对项目根路径）；散落即 WARN。`cursor.execute('PRAGMA ...')` 这类连接初始化参数不算业务数据访问，不计入扫描。
3. **接口稳定**：API 路径与字段不得因接入底座而变动。这条由人评审，检查器不判定。

## 使用

```bash
./start.sh contract:check                  # 检查当前项目
./start.sh contract:check /path/to/proj    # 检查指定项目
./start.sh contract:check --json           # 机器可读报告
./start.sh contract:check --strict         # WARN 也视为失败
```

退出码：`0` = 合规（可带 WARN），`1` = 存在 FAIL，或 `--strict` 下存在 WARN。

## 契约登记文件

```json
{
  "contract": "v1",
  "tier": 2,
  "project": "django-web-base",
  "role": "reference",
  "notes": "",
  "raw_sql_allowlist": ["django/config/urls.py"]
}
```

`raw_sql_allowlist` 里写的是**明确知情的例外**（本例为健康检查的 `SELECT 1`），不是豁免通行证：新增条目时应在 `notes` 里说明理由。

## 版本演进

`contract` 值与本文件头部版本一致。**新增或收紧检查项升次版本**（v1 → v2），已登记项目不会因模板升级被静默判为不合规；措辞与示例修正不升版本。
