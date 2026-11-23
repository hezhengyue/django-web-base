import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import warnings
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from common.email.password import generate_secure_password, send_temp_password_email
from config.urls import health_check, media_download


class EmailTest(TestCase):
    """模板测试：不发送真实邮件，也不使用任何个人邮箱。"""

    def test_send_password_email(self):
        password = generate_secure_password()

        with patch(
            'common.email.password.send_password_email_task.delay',
            return_value=Mock(id='task-test-001'),
        ) as delay_mock:
            task_id = send_temp_password_email(
                user_email='test@example.com',
                password=password,
                username='测试用户',
            )

        self.assertEqual(task_id, 'task-test-001')
        delay_mock.assert_called_once_with(
            user_email='test@example.com',
            password=password,
            username='测试用户',
        )


class AuthRedirectTest(TestCase):
    """模板只有 admin，登录相关跳转不能落到 Django 默认的 accounts 路由。"""

    def test_admin_redirects(self):
        self.assertEqual(settings.LOGIN_URL, '/admin/login/')
        self.assertEqual(settings.LOGIN_REDIRECT_URL, '/admin/')
        self.assertEqual(settings.LOGOUT_REDIRECT_URL, '/admin/login/')


class RuntimeConfigTest(TestCase):
    """settings 运行时目录与 Axes 参数：import 阶段不崩、路径可重定向、参数可配。"""

    def test_ensure_dir_only_warns_when_unwritable(self):
        from config.settings import _ensure_dir

        blocker = tempfile.NamedTemporaryFile()
        self.addCleanup(blocker.close)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            _ensure_dir(Path(blocker.name) / 'child', 'TEST_DIR')
        self.assertTrue(any(issubclass(w.category, RuntimeWarning) for w in caught))

    def test_runtime_dir_precedence(self):
        from config import settings as settings_module

        # RUNTIME_DIR 是 import 期常量，用 patch.object 模拟；独立 *DIR 走环境变量。
        with patch.object(settings_module, 'RUNTIME_DIR', '/tmp/rt'):
            with patch.dict(os.environ):
                os.environ.pop('DATA_DIR', None)
                self.assertEqual(
                    settings_module._runtime_dir('DATA_DIR', 'data'),
                    Path('/tmp/rt/data'),
                )
                with patch.dict(os.environ, {'DATA_DIR': '/custom/data'}):
                    self.assertEqual(
                        settings_module._runtime_dir('DATA_DIR', 'data'),
                        Path('/custom/data'),
                    )

    def test_axes_cooldown_from_env(self):
        script = (
            'from django.conf import settings; '
            'print(settings.AXES_FAILURE_LIMIT, int(settings.AXES_COOLOFF_TIME.total_seconds()/60))'
        )
        env = {
            **os.environ,
            'DJANGO_SETTINGS_MODULE': 'config.settings',
            'SECRET_KEY': 'test',
            'DEBUG': 'false',
            'STANDALONE': 'True',
            'USE_HTTPS': 'false',
            'EMAIL_ENABLED': 'false',
            'AXES_FAILURE_LIMIT': '3',
            'AXES_COOLOFF_MINUTES': '10',
        }
        result = subprocess.run(
            [sys.executable, '-c', script],
            cwd=str(Path(__file__).resolve().parent.parent),
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '3 10')


class HealthCheckTest(TestCase):
    """健康检查必须执行真实查询；缓存连接不能冒充 DB 可用。"""

    def test_healthy_when_query_ok(self):
        request = RequestFactory().get('/health/')
        response = health_check(request)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'"database": "ok"', response.content)

    def test_unhealthy_when_db_unavailable(self):
        request = RequestFactory().get('/health/')
        # 没有真实 DB 故障也能验证：cursor() 抛错即判定 unavailable。
        with patch('config.urls.connection') as mock_conn:
            mock_conn.cursor.side_effect = Exception('db down')
            response = health_check(request)
        self.assertEqual(response.status_code, 503)
        self.assertIn(b'"database": "unavailable"', response.content)


class MediaDownloadTest(TestCase):
    """上传文件下载视图：必须登录且为 staff，并拦截目录穿越。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media_root = Path(self.tmp.name) / 'media'
        self.media_root.mkdir()
        (self.media_root / 'hello.txt').write_text('secret', encoding='utf-8')
        # 放在 media 目录外，用于验证 ../ 穿越被拦截
        Path(self.tmp.name, 'outside.txt').write_text('outside', encoding='utf-8')

        User = get_user_model()
        self.normal_user = User.objects.create_user(username='normal', password='pass12345')
        self.staff_user = User.objects.create_user(
            username='staff', password='pass12345', is_staff=True
        )

    def _get(self, path):
        with override_settings(MEDIA_ROOT=self.media_root):
            return self.client.get(path)

    def test_anonymous_is_redirected(self):
        response = self._get('/media/hello.txt')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login/', response['Location'])

    def test_non_staff_is_redirected(self):
        self.client.force_login(self.normal_user)
        response = self._get('/media/hello.txt')
        self.assertEqual(response.status_code, 302)

    def test_staff_can_download(self):
        self.client.force_login(self.staff_user)
        response = self._get('/media/hello.txt')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'secret')

    def test_path_traversal_is_blocked(self):
        request = RequestFactory().get('/media/../outside.txt')
        request.user = self.staff_user
        with override_settings(MEDIA_ROOT=self.media_root):
            with self.assertRaises(Http404):
                media_download(request, '../outside.txt')


class ContractCheckTest(SimpleTestCase):
    """接入契约检查器：纯 AST 判定，不 import settings、不依赖数据库。"""

    SETTINGS = """\
SECRET_KEY = env('SECRET_KEY', default='')
LOGIN_URL = '/admin/login/'
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'axes',
    'auditlog',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'auditlog.middleware.AuditlogMiddleware',
    'axes.middleware.AxesMiddleware',
]
AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]
STANDALONE = True
"""

    WSGI = """\
import os
from django.core.wsgi import get_wsgi_application
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
application = get_wsgi_application()
"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = (
            Path(__file__).resolve().parent.parent.parent
            / 'scripts' / 'contract_check.py'
        )
        spec = importlib.util.spec_from_file_location('contract_check_under_test', path)
        cls.checker = importlib.util.module_from_spec(spec)
        # dataclass 在 3.13 会按 __module__ 回查 sys.modules，必须先注册
        sys.modules[spec.name] = cls.checker
        spec.loader.exec_module(cls.checker)

    @property
    def repo_root(self):
        return Path(__file__).resolve().parent.parent.parent

    def make_project(self, settings_text=None, tier=2, notes='', allowlist=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'django' / 'config').mkdir(parents=True)
        (root / 'django' / 'core').mkdir(parents=True)
        (root / 'django' / 'config' / 'settings.py').write_text(
            settings_text if settings_text is not None else self.SETTINGS,
            encoding='utf-8',
        )
        (root / 'django' / 'config' / 'wsgi.py').write_text(self.WSGI, encoding='utf-8')
        marker = {
            'contract': 'v1', 'tier': tier, 'project': 'fixture',
            'role': 'test', 'notes': notes,
            'raw_sql_allowlist': allowlist or [],
        }
        (root / '.contract.json').write_text(json.dumps(marker), encoding='utf-8')
        return root

    def write_marker(self, root, **updates):
        marker = json.loads((root / '.contract.json').read_text(encoding='utf-8'))
        marker.update(updates)
        (root / '.contract.json').write_text(
            json.dumps(marker), encoding='utf-8'
        )

    def codes_at(self, report, level):
        return {f.code for f in report.of(level)}

    def test_reference_project_is_fully_compliant(self):
        report = self.checker.check_project(self.repo_root)
        self.assertEqual(report.status, 'COMPLIANT', self.checker.render_text(report))
        self.assertEqual(report.fails, [])
        self.assertEqual(report.warns, [])

    def test_tier1_stays_hard_in_tier3_project(self):
        root = self.make_project(
            settings_text=self.SETTINGS.replace("    'axes',\n", ''),
            tier=3,
            notes='承载模式：业务数据由自建库管理',
        )
        report = self.checker.check_project(root)
        self.assertIn('axes_app', self.codes_at(report, 'FAIL'))
        self.assertNotIn('tier3_notes', self.codes_at(report, 'WARN'))

    def test_secret_key_literal_is_rejected(self):
        root = self.make_project(
            settings_text=self.SETTINGS.replace(
                "SECRET_KEY = env('SECRET_KEY', default='')",
                "SECRET_KEY = 'django-insecure-fixed'",
            )
        )
        report = self.checker.check_project(root)
        self.assertIn('secret_key_literal', self.codes_at(report, 'FAIL'))

    def test_contract_version_mismatch_is_rejected(self):
        root = self.make_project()
        self.write_marker(root, contract='v0')
        report = self.checker.check_project(root)
        self.assertIn('contract_marker', self.codes_at(report, 'FAIL'))

    def test_raw_sql_allowlist_suppresses_warning(self):
        root = self.make_project()
        (root / 'django' / 'core' / 'adapter.py').write_text(
            "import sqlite3\nsqlite3.connect('legacy.db')\n", encoding='utf-8'
        )
        self.assertIn(
            'raw_sql_scope',
            self.codes_at(self.checker.check_project(root), 'WARN'),
        )
        self.write_marker(root, raw_sql_allowlist=['django/core/adapter.py'])
        self.assertNotIn(
            'raw_sql_scope',
            self.codes_at(self.checker.check_project(root), 'WARN'),
        )

    def test_pragma_connection_setup_is_not_raw_sql(self):
        root = self.make_project()
        target = root / 'django' / 'common'
        target.mkdir()
        (target / 'apps.py').write_text(
            "with connection.cursor() as cursor:\n"
            "    cursor.execute('PRAGMA journal_mode=WAL')\n"
            "    cursor.execute('PRAGMA busy_timeout=20000')\n",
            encoding='utf-8',
        )
        self.assertNotIn(
            'raw_sql_scope',
            self.codes_at(self.checker.check_project(root), 'WARN'),
        )

    def test_virtualenv_is_not_scanned(self):
        root = self.make_project()
        venv = root / 'django' / '.venv-check' / 'Lib' / 'site-packages' / 'django'
        venv.mkdir(parents=True)
        (venv / 'base.py').write_text(
            "import sqlite3\nsqlite3.connect('third-party.db')\n", encoding='utf-8'
        )
        self.assertEqual(self.checker.check_project(root).warns, [])

    def test_tier3_requires_notes(self):
        root = self.make_project(tier=3)
        self.assertIn(
            'tier3_notes',
            self.codes_at(self.checker.check_project(root), 'WARN'),
        )
        self.write_marker(root, notes='业务数据由自建库管理，审计走双轨')
        self.assertNotIn(
            'tier3_notes',
            self.codes_at(self.checker.check_project(root), 'WARN'),
        )

    def test_json_report_shape(self):
        report = self.checker.check_project(self.make_project())
        data = self.checker.build_json(report)
        self.assertEqual(data['contract'], 'v1')
        self.assertEqual(data['summary']['FAIL'], 0)
        self.assertIsInstance(data['findings'], list)

    def test_strict_mode_fails_on_warning(self):
        root = self.make_project()
        (root / 'django' / 'core' / 'legacy.py').write_text(
            "import pymysql\npymysql.connect(host='db')\n", encoding='utf-8'
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.checker.main([str(root)]), 0)
            self.assertEqual(self.checker.main([str(root), '--strict']), 1)
