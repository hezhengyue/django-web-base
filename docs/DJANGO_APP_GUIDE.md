# DJANGO_APP_GUIDE.md —— App 划分与接入硬性规定

> 新增业务 App 前必读。目录分层见 `PROJECT_STRUCTURE.md`，命名与数据规范见 `CODING_STANDARDS.md`。

## 1. 划分原则

按**业务领域 / 独立业务能力**划分，例如 `assets`（资产管理）、`inventory`（库存）。

- ✅ 一个领域一个 App，内含该领域全部模型、视图、后台、任务 Handler、测试。
- ❌ 按技术文件类型建全局 App（`global_models/`、`all_views/`）。
- ❌ 按单张表建 App（`user_app`、`log_app`）。
- ❌ 为"以后可能用"先建空 App、空文件。

## 2. 渐进式内部结构（按需创建，禁止提前建空文件）

| 阶段 | 文件 | 何时创建 |
| --- | --- | --- |
| 默认 | `models.py`、`admin.py`、`views.py`、`urls.py`、`tests.py`、`apps.py` | 有对应职责才建；无 View 就不建 `views.py` |
| 写逻辑复杂（多表事务、审计、跨对象状态变更） | `services.py` | 有编排与事务边界时建 |
| 读逻辑复杂（聚合、联表优化） | `selectors.py` | 查询逻辑从 View/Service 中分离时建 |
| 单文件过大 | 同名包 `services/` 或 `models/` | 必须带 `__init__.py`，保持原导入路径可用 |
| 业务后台任务 | `job_handlers.py` | 有可观测/可重试任务时建，见第 6 条 |

正例：`assets/` 下有 `models.py`、`services.py`、`selectors.py`、`job_handlers.py`、`tests.py`。
反例：新建 App 就先铺满 `services.py` / `selectors.py` / `utils.py`，里面全是 `pass`。

## 3. 新 App 接入 6 条铁律

1. **INSTALLED_APPS**：使用完整 `AppConfig` 路径并登记到 `config/settings.py` 的 `BUSINESS_APPS`，不改其他三段。
   ```python
   # ✅
   BUSINESS_APPS = ['assets.apps.AssetsConfig']
   # ❌
   BUSINESS_APPS = ['assets']
   ```

2. **AppConfig.ready()**：仅允许注册 signals、jobs handler、审计钩子；**严禁执行数据库查询、网络请求或启动线程**。
   ```python
   # ✅
   def ready(self):
       from . import signals  # noqa: F401
       from jobs.handlers.registry import register_handler
       from .job_handlers import ImportAssetHandler
       register_handler('assets.import', ImportAssetHandler)

   # ❌
   def ready(self):
       Asset.objects.count()          # 触发 DB 查询
       requests.get('https://...')    # 网络请求
       threading.Thread(...).start()  # 启动线程
   ```

3. **路由命名空间**：有路由的 App 必须在 `urls.py` 声明 `app_name = "<app_name>"`，由 `config/urls.py` 用 `include()` 一级挂载，代码与模板一律用带命名空间的 `reverse()`。
   ```python
   # assets/urls.py
   app_name = 'assets'
   urlpatterns = [path('<int:pk>/', asset_detail, name='asset_detail')]

   # ✅ reverse('assets:asset_detail', args=[pk])
   # ❌ reverse('asset_detail', args=[pk])
   ```
   注：底座 `jobs/urls.py` 已声明 `app_name = 'jobs'`，`jobs/tests.py` 已改用 `jobs:job_detail` / `jobs:job_logs`。

4. **模板与静态文件位置**：业务专属放 App 内部 `assets/templates/assets/`、`assets/static/assets/`；只有全局公共模板或**全局覆写 Django Admin**模板才放 `django/templates/`。jobs 的 Admin 模板就归位在 `django/jobs/templates/admin/jobs/job/change_form.html`。

5. **业务后台任务边界**：Handler 写在业务 App 内部（如 `assets/job_handlers.py`），在该 App 的 `apps.py` `ready()` 中注册到 `jobs.handlers.registry`；**严禁往 `django/jobs/handlers/` 追加业务代码**。需要进度/日志/重试的任务用 `JobService.create()` + `dispatch()`；纯轻量系统级异步或周期清理才用普通 `tasks.py`。
   ```python
   # ✅ assets/job_handlers.py
   class ImportAssetHandler(BaseHandler):
       def handle(self): ...

   # ❌ 在 django/jobs/handlers/mail.py 旁边追加 import_asset.py
   ```

6. **配置项**：统一在 `config/settings.py` 以 `<APP_NAME>_<SETTING_NAME>` 声明并同步到 `.env.example`；**严禁业务代码直接调用 `os.environ` / `os.getenv`**。
   ```python
   # ✅ settings.py
   ASSETS_IMPORT_BATCH_SIZE = env.int('ASSETS_IMPORT_BATCH_SIZE', default=100)
   # 业务代码
   from django.conf import settings
   batch = settings.ASSETS_IMPORT_BATCH_SIZE

   # ❌ 业务代码里 os.getenv('ASSETS_IMPORT_BATCH_SIZE')
   ```

## 4. 接入自检清单

- [ ] `BUSINESS_APPS` 已登记完整 AppConfig 路径
- [ ] `ready()` 无 I/O
- [ ] `app_name` 已声明，`reverse()` 带命名空间
- [ ] 模板/静态文件在 App 内部
- [ ] Handler 在业务 App 内、已注册，`jobs/handlers/` 未改动
- [ ] 配置项已在 settings 与 `.env.example` 同步
- [ ] `makemigrations --check --dry-run` 干净、`manage.py test` 通过、`contract_check.py --strict` 0 FAIL / 0 WARN
