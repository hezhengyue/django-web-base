#!/usr/bin/env python3
# scripts/contract_check.py
"""接入契约静态检查器（CONTRACT.md 的机器可读形式）。

只用标准库 + AST 读源码，绝不 import Django settings：
  - 不触发 settings import 阶段的目录创建 / 环境变量校验
  - 目标机未装齐 Django 依赖时也能检查

退出码：0 = 合规（可带 WARN），1 = 有 FAIL，或 --strict 下有 WARN。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

CONTRACT_VERSION = "v1"
VALID_TIERS = (1, 2, 3)

TIER_TITLES = {
    1: "第 1 层 强制统一",
    2: "第 2 层 红利",
    3: "第 3 层 例外",
}

CONNECT_RE = re.compile(
    r"\b(?:sqlite3|pymysql|psycopg2|psycopg|mysql\.connector)\.connect\s*\("
)
CURSOR_EXECUTE_RE = re.compile(r"\bcursor\.execute\s*\(")
# PRAGMA 是连接初始化参数（如 WAL / busy_timeout），不是业务数据访问，不计入裸 SQL
PRAGMA_EXEC_RE = re.compile(
    r"\bcursor\.execute\(\s*['\"]PRAGMA\b[^'\"]*['\"]\s*\)", re.IGNORECASE
)
IGNORED_DIRS = {
    "__pycache__", "site-packages", "dist-packages", "node_modules",
    "build", "dist", ".git", "migrations",
}


def is_ignored_path(rel: str) -> bool:
    parts = Path(rel).parts
    if any(p in IGNORED_DIRS for p in parts):
        return True
    return any(p.startswith(".venv") or p == "venv" for p in parts)


@dataclass(frozen=True)
class Finding:
    level: str  # PASS / INFO / WARN / FAIL
    tier: int
    code: str
    message: str
    hint: str = ""


class Report:
    def __init__(self, root: Path, marker: dict, tier: int):
        self.root = root
        self.marker = marker
        self.tier = tier
        self.findings: list[Finding] = []

    def check(self, ok: bool, level: str, tier: int, code: str,
              message: str, hint: str = "") -> None:
        self.findings.append(
            Finding("PASS" if ok else level, tier, code, message, "" if ok else hint)
        )

    def info(self, used: bool, tier: int, code: str,
             message: str, hint: str = "") -> None:
        self.findings.append(
            Finding("PASS" if used else "INFO", tier, code,
                    message if used else f"未启用：{message}", "" if used else hint)
        )

    def of(self, level: str) -> list[Finding]:
        return [f for f in self.findings if f.level == level]

    @property
    def fails(self) -> list[Finding]:
        return self.of("FAIL")

    @property
    def warns(self) -> list[Finding]:
        return self.of("WARN")

    @property
    def status(self) -> str:
        if self.fails:
            return "NONCOMPLIANT"
        if self.warns:
            return "COMPLIANT_WITH_NOTES"
        return "COMPLIANT"


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def parse_python(path: Path) -> tuple[ast.Module | None, str | None]:
    text = read_text(path)
    if text is None:
        return None, None
    try:
        return ast.parse(text), text
    except SyntaxError:
        return None, text


def list_values(tree: ast.Module | None, name: str) -> set[str] | None:
    """取模块级 NAME = [...] / NAME += [...] 中的字符串常量。"""
    if tree is None:
        return None
    found: set[str] | None = None

    def merge(values: set[str]) -> None:
        nonlocal found
        found = values if found is None else found | values

    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            continue
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            targets = [node.target]
        if not any(isinstance(t, ast.Name) and t.id == name for t in targets):
            continue
        value = node.value
        if isinstance(value, (ast.List, ast.Tuple, ast.Set)):
            merge({
                elt.value for elt in value.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            })
        elif isinstance(value, ast.Constant) and isinstance(value.value, str):
            merge({value.value})
    return found


def assignment_node(tree: ast.Module | None, name: str) -> ast.AST | None:
    if tree is None:
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return node
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == name:
                return node
    return None


def has_name_in_source(tree: ast.Module | None, name: str) -> bool:
    if tree is None:
        return False
    return any(isinstance(node, ast.Name) and node.id == name for node in ast.walk(tree))


def load_marker(root: Path) -> tuple[dict, str | None]:
    path = root / ".contract.json"
    text = read_text(path)
    if text is None:
        return {}, "缺少项目根 .contract.json"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return {}, f".contract.json 不是合法 JSON：{exc.msg}"
    if not isinstance(data, dict):
        return {}, ".contract.json 顶层必须是对象"
    if data.get("contract") != CONTRACT_VERSION:
        return data, (
            f"契约版本不匹配：声明 {data.get('contract')!r}，"
            f"当前检查器为 {CONTRACT_VERSION}"
        )
    if data.get("tier") not in VALID_TIERS:
        return data, f"tier 必须是 {VALID_TIERS} 之一，当前为 {data.get('tier')!r}"
    return data, None


def scan_raw_sql(root: Path, allowlist: set[str]) -> list[str]:
    django_dir = root / "django"
    if not django_dir.is_dir():
        return []
    hits: list[str] = []
    for path in django_dir.rglob("*.py"):
        rel = path.relative_to(root).as_posix()
        if rel in allowlist or is_ignored_path(rel):
            continue
        text = read_text(path)
        if not text:
            continue
        cleaned = PRAGMA_EXEC_RE.sub("", text)
        if CONNECT_RE.search(cleaned) or CURSOR_EXECUTE_RE.search(cleaned):
            hits.append(rel)
    return sorted(hits)


def check_project(root: Path) -> Report:
    root = Path(root).resolve()
    marker, marker_error = load_marker(root)
    tier = marker.get("tier") if marker.get("tier") in VALID_TIERS else 2
    report = Report(root, marker, tier)

    settings_path = root / "django" / "config" / "settings.py"
    settings_tree, settings_source = parse_python(settings_path)
    apps = list_values(settings_tree, "INSTALLED_APPS") or set()
    middleware = list_values(settings_tree, "MIDDLEWARE") or set()
    backends = list_values(settings_tree, "AUTHENTICATION_BACKENDS") or set()

    # ---------------- 第 1 层：强制统一 ----------------
    wsgi_path = root / "django" / "config" / "wsgi.py"
    wsgi_tree, wsgi_source = parse_python(wsgi_path)
    wsgi_assign = assignment_node(wsgi_tree, "application") if wsgi_tree else None
    wsgi_ok = (
        wsgi_tree is not None
        and wsgi_assign is not None
        and "get_wsgi_application" in (wsgi_source or "")
    )
    report.check(
        wsgi_ok, "FAIL", 1, "entry_wsgi",
        "统一入口 django/config/wsgi.py 暴露 application",
        "保留模板的 config.wsgi:application，不要改用自定义 server 入口",
    )

    report.check(
        settings_tree is not None, "FAIL", 1, "settings_parse",
        "settings.py 存在且可静态解析",
        f"检查 {settings_path} 是否存在、语法是否正确",
    )

    report.check(
        "django.contrib.auth" in apps, "FAIL", 1, "auth_app",
        "INSTALLED_APPS 含 django.contrib.auth",
        "Django Auth 必须是唯一认证体系，不要自建登录模块",
    )
    report.check(
        "django.contrib.auth.middleware.AuthenticationMiddleware" in middleware,
        "FAIL", 1, "auth_middleware",
        "MIDDLEWARE 含 AuthenticationMiddleware",
    )
    report.check(
        "axes" in apps, "FAIL", 1, "axes_app",
        "INSTALLED_APPS 含 axes",
    )
    report.check(
        "axes.middleware.AxesMiddleware" in middleware,
        "FAIL", 1, "axes_middleware",
        "MIDDLEWARE 含 AxesMiddleware",
    )
    report.check(
        "axes.backends.AxesStandaloneBackend" in backends,
        "FAIL", 1, "axes_backend",
        "AUTHENTICATION_BACKENDS 含 AxesStandaloneBackend",
    )
    report.check(
        {"django.middleware.security.SecurityMiddleware",
         "django.middleware.csrf.CsrfViewMiddleware"} <= middleware,
        "FAIL", 1, "security_middleware",
        "SecurityMiddleware 与 CsrfViewMiddleware 均在 MIDDLEWARE",
        "安全中间件不得摘除",
    )

    login_node = assignment_node(settings_tree, "LOGIN_URL")
    report.check(
        login_node is not None, "FAIL", 1, "login_url",
        "LOGIN_URL 已显式声明",
        "settings 中显式设置 LOGIN_URL（模板为 /admin/login/）",
    )

    secret_node = assignment_node(settings_tree, "SECRET_KEY")
    secret_literal = (
        isinstance(secret_node, ast.Assign)
        and isinstance(secret_node.value, ast.Constant)
        and isinstance(secret_node.value.value, str)
        and secret_node.value.value.startswith("django-insecure")
    )
    report.check(
        secret_node is not None and not secret_literal, "FAIL", 1,
        "secret_key_literal",
        "SECRET_KEY 由环境变量提供，未硬编码 insecure 值",
        "使用 env('SECRET_KEY')，不要提交字面量密钥",
    )

    report.check(
        not marker_error, "FAIL", 1, "contract_marker",
        "契约标记合法且版本匹配",
        marker_error or "",
    )

    # ---------------- 第 2 层：红利（软报告） ----------------
    report.info("django.contrib.admin" in apps, 2, "admin_app",
                "django.contrib.admin 已启用", "新项目默认启用 admin")
    report.info("auditlog" in apps, 2, "auditlog_app",
                "auditlog 已启用", "新项目默认启用操作审计")
    report.info("auditlog.middleware.AuditlogMiddleware" in middleware, 2,
                "auditlog_middleware", "AuditlogMiddleware 已启用")

    models_path = root / "django" / "core" / "models.py"
    models_source = read_text(models_path) or ""
    report.info(
        "models.Model" in models_source or "AbstractUser" in models_source,
        2, "orm_models", "core/models.py 使用 ORM 模型",
    )
    report.info(
        any((root / "django").glob("*/migrations/0*.py")),
        2, "migrations", "存在 migrations 迁移记录",
    )
    report.info(
        "STANDALONE" in (settings_source or ""),
        2, "dual_mode", "保留双模式开关",
    )
    report.info(
        any(
            p.name == "tests.py" or p.name.startswith("test_") or p.name.endswith("_test.py")
            for p in (root / "django").rglob("*.py")
        ),
        2, "tests", "存在自动化测试",
    )

    # ---------------- 第 3 层：例外（软报告） ----------------
    allowlist = set(marker.get("raw_sql_allowlist") or [])
    raw_sql_files = scan_raw_sql(root, allowlist)
    report.check(
        not raw_sql_files, "WARN", 3, "raw_sql_scope",
        "裸 SQL 仅在登记的例外文件中",
        "散落文件：" + ", ".join(raw_sql_files) + "；"
        "收口到单一数据访问层，或写入 .contract.json 的 raw_sql_allowlist 并说明理由",
    )

    if tier == 3:
        report.check(
            bool(str(marker.get("notes") or "").strip()), "WARN", 3, "tier3_notes",
            "tier 3 已标注设计决策与技术债",
            "在 .contract.json 的 notes 写明数据归属、未启用的底座能力与风险",
        )
    else:
        report.findings.append(
            Finding("INFO", 3, "tier3_notes", "不适用：当前不是承载模式")
        )

    return report


def render_text(report: Report) -> str:
    lines = [
        f"{report.root.name} — 接入契约 {CONTRACT_VERSION} "
        f"（tier {report.tier} / {report.marker.get('role', 'unspecified')}）",
        "",
    ]
    for tier, title in TIER_TITLES.items():
        items = [f for f in report.findings if f.tier == tier]
        if not items:
            continue
        passed = sum(1 for f in items if f.level == "PASS")
        actionable = sum(1 for f in items if f.level in ("FAIL", "WARN"))
        summary = f"{passed} PASS / {actionable} 待处理"
        lines.append(f"[{title}]  {summary}")
        for finding in items:
            lines.append(f"  {finding.level:<5} {finding.code:<22} {finding.message}")
            if finding.hint:
                lines.append(f"          ↳ {finding.hint}")
        lines.append("")

    status_labels = {
        "COMPLIANT": "COMPLIANT  合规",
        "COMPLIANT_WITH_NOTES": "COMPLIANT WITH NOTES  合规，但有标注项",
        "NONCOMPLIANT": "NONCOMPLIANT  不合规",
    }
    lines.append(
        f"结论：{status_labels[report.status]} — "
        f"{len(report.fails)} FAIL / {len(report.warns)} WARN"
    )
    return "\n".join(lines)


def build_json(report: Report) -> dict:
    return {
        "contract": CONTRACT_VERSION,
        "project": report.root.name,
        "root": str(report.root),
        "tier": report.tier,
        "role": report.marker.get("role", ""),
        "status": report.status,
        "summary": {
            level: len(report.of(level))
            for level in ("PASS", "INFO", "WARN", "FAIL")
        },
        "findings": [asdict(f) for f in report.findings],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="检查 Django 项目是否符合 django-web-base 接入契约"
    )
    parser.add_argument("root", nargs="?", default=".", help="项目根目录（默认当前目录）")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--strict", action="store_true", help="WARN 也视为失败")
    args = parser.parse_args(argv)

    report = check_project(Path(args.root))
    if args.json:
        print(json.dumps(build_json(report), ensure_ascii=False, indent=2))
    else:
        print(render_text(report))

    if report.fails or (args.strict and report.warns):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
