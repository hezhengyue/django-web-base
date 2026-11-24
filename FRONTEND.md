# FRONTEND.md —— 前端接入约定

本底座**不绑定任何前端技术栈**。原生 Django Admin 是默认前端（契约强制项），派生项目要接 Vue / React / 小程序 / 服务端模板都行，只要按本文与后端交互。

本文描述的是**后端已经实现的接线**，不是待建功能；改这些约定必须同步改代码与本文。它不是契约检查项，不升契约版本。

## 1. 认证与会话

- 唯一认证体系是 Django Auth + Session Cookie，**没有 JWT / OAuth token 端点**，不要自造 token 表。
- 登录走标准 `authenticate()` + `login()`；Admin 入口是 `/admin/login/`，自建登录页同理。
- `SESSION_COOKIE_AGE=1200`（20 分钟）；`USE_HTTPS=true` 时 Cookie 带 `Secure`。
- 裸机前置 TLS 终止时必须设 `STANDALONE_USE_HTTPS=true`，否则 Cookie 的 `Secure` 不会开启。
- 退出登录走 `logout()`，会触发审计 `logout` 事件。

## 2. CSRF

- 默认请求头是 `X-CSRFToken`（settings 里 `CSRF_HEADER_NAME='HTTP_X_CSRFTOKEN'`）。
- 写请求（`POST` / `PUT` / `PATCH` / `DELETE`）必须先 `GET` 拿到 `csrftoken` Cookie，再在**请求头**显式带回；Cookie 不会自动变成请求头。
- 既有前端用别的头名时改 `.env` 的 `CSRF_HEADER_NAME`，**不要改后端代码**。例如前端传 `X-CSRF-Token`，对应设 `CSRF_HEADER_NAME=HTTP_X_CSRF_TOKEN`。
- 禁止在后端加 `csrf_exempt` 绕过（契约门禁会拦）；前端跨域场景用 `CSRF_HEADER_NAME` 对齐，而非关校验。

## 3. 登录失败与账号锁定

- 阈值 5 次、冷却 60 分钟，锁定维度为 `IP + username`，登录成功清零（可用 `AXES_FAILURE_LIMIT` / `AXES_COOLOFF_MINUTES` 调整）。
- 锁定时由 `common.utils.axes.axes_lockout_response` 返回：
  - `/api/` 开头，或 `Accept` / `Content-Type` 含 `application/json` → **403 JSON**：`{"ok": false, "msg": "失败次数过多，请 60 分钟后再试"}`
  - 其余 → 中文 HTML 403
- 前端必须识别 `403 + ok=false` 为**账号锁定**，展示冷却提示并停止重试；不要当网络错误轮询，否则会持续触发锁定逻辑。
- 建议前端 API 统一放 `/api/` 前缀，确保拿到 JSON 而非 HTML。

## 4. 请求追踪 `X-Request-ID`

- 每个响应都带 `X-Request-ID`：前端可传同名请求头透传自己的 trace id；后端校验后（64 字符内、仅字母数字 `-_.`）原样回写，非法或超长则自动生成 16 位 hex。
- 前端应记录该值。它与审计日志的 `request_id` 字段一一对应，是前后端对账排障的唯一线索。

## 5. 代理头与真实 IP

- Nginx 对 `X-Real-IP` / `X-Forwarded-For` / `X-Forwarded-Proto` 采用**覆盖**而非追加。
- 前端 / 客户端不要自己传这些头——传了也会被覆盖；Axes 的锁定维度与审计的 `remote_addr` 都取自这里，伪造 IP 无法绕过。
- 裸机直连保持 `TRUST_LOCAL_PROXY=false`；只有前置本机反代时才设 `true`，并建议 `STANDALONE_HOST=127.0.0.1`，避免外部直连端口伪造协议头。

## 6. 健康检查

- `GET /health/` → `200 {"status":"healthy","service":"...","database":"ok"}`；数据库不通时 `503` 且 `database="unavailable"`。
- 网关 / 前端探活用这个端点，不要探 `/admin/`（会 302 到登录页）。

## 7. 静态资源与媒体文件

- `/static/` 由 Nginx 直出，文件名**无内容哈希**，缓存 1 小时。前端构建更新后要主动破缓存（加版本号 query 参数），否则最多 1 小时内可能用到旧 JS/CSS。
- `/media/` 走 Django 的 `staff_member_required` 鉴权视图：匿名 / 非 staff 会重定向到 Admin 登录，**不能当公开静态资源用**；`../` 穿越由 `safe_join` 拦截。
- 需要公开访问的图片（如 logo）放 `django/static/img/`，走 `/static/`。
- 单次上传上限默认 50 MB（`MAX_UPLOAD_MB`）。

## 8. 错误响应

除 `/health/` 与第 3 节的锁定响应外，底座**不提供统一 JSON 错误封装**：其余错误是 Django 默认格式（HTML 403/404、Admin 表单错误）。派生项目自建 API 时自行定义错误结构，底座不强加。

## 9. 建议接入顺序

1. 先判断原生 Admin 是否已够用；够用就不引入额外前端。
2. 用 `/health/` 验证后端可用。
3. 对齐 `CSRF_HEADER_NAME`。
4. 接登录，并故意失败 5 次验证 403 JSON 的锁定提示。
5. 所有请求记录 `X-Request-ID`，审计排障时对账。
6. 资源按 `/static/`（公开）与 `/media/`（鉴权）分类放置。
