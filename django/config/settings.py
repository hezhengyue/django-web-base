# config/settings.py
"""
双模式统一底座配置

  STANDALONE=False  Docker 全家桶模式：
      Nginx + PostgreSQL + Redis + Celery/Beat + Gunicorn
  STANDALONE=True   裸机便携模式：
      便携 Python 3.12 + SQLite(WAL) + WhiteNoise + Waitress，零外部服务

两种模式共用同一份代码、同一套原生 Django Admin / Axes / 独立 audit app 统一审计。
"""

import os
import sys
import warnings
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote_plus

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

env = environ.Env()
# 优先级：进程环境变量 > 项目根目录 .env > 代码默认值
environ.Env.read_env(PROJECT_ROOT / '.env')


# ===================== 📂 运行时目录策略 =====================
# RUNTIME_DIR 是「统一可写区」总开关：设置后，未单独指定的运行时目录自动落到它下面。
# 例如项目根只读时设 RUNTIME_DIR=/var/lib/myapp，则 DATA_DIR/CACHE_DIR/STATIC_ROOT/
# MEDIA_ROOT/LOG_DIR 分别解析为 /var/lib/myapp/{data,data/cache,staticfiles,media,logs}。
# 单独设置任一路径变量时以它为最高优先级，兼容既有 .env。
RUNTIME_DIR = env('RUNTIME_DIR', default='').strip()


def _runtime_dir(var_name, subdir):
    explicit = env(var_name, default='').strip()
    if explicit:
        return Path(explicit)
    if RUNTIME_DIR:
        return Path(RUNTIME_DIR) / subdir
    return BASE_DIR / subdir


def _ensure_dir(path, label):
    """仅 best-effort 预建目录，失败只告警，不中断 import。

    settings 在 import 阶段执行，任何命令（check/collectstatic/test）都会经过这里。
    「项目根 root:root 只读、只有运行时目录归服务用户可写」的部署模型下，
    直接 mkdir 会抛 PermissionError 导致服务根本起不来。目录预建的实际责任
    交给启动入口（standalone:init / install 脚本）；这里失败只告警。
    """
    try:
        Path(path).mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        warnings.warn(
            f'无法创建 {label} 目录 {path}（{exc}）；请确认已由启动入口预建且可写。',
            RuntimeWarning,
        )


# ===================== 🌟 运行模式开关 =====================
SECRET_KEY = env('SECRET_KEY', default='')
DJANGO_ADMIN_PASSWORD = env('DJANGO_ADMIN_PASSWORD', default='')
DEBUG = env.bool('DEBUG', default=False)
STANDALONE = env.bool('STANDALONE', default=False)
# 容器内检测仅作参考；STANDALONE 显式开启时一律按裸机模式处理
IN_DOCKER = os.path.exists('/.dockerenv') and not STANDALONE
# HTTPS 与 DEBUG 解耦：裸机内网 HTTP 时显式写 USE_HTTPS=false
USE_HTTPS = env.bool('USE_HTTPS', default=not DEBUG)
# 裸机默认按无 TLS 处理：直接调用 manage.py 时也生效，避免复用 Docker .env
# 导致 Secure Cookie / CSRF origin 在 HTTP 下失效。前置了 TLS 终止时显式开启。
STANDALONE_USE_HTTPS = env.bool('STANDALONE_USE_HTTPS', default=False)
# 本机反代（Waitress 前放 Nginx/Caddy 做 TLS 终止）时，默认信任其转发的头，
# 这样 request.is_secure() 与真实 IP 都能正确工作；裸机直连保持默认剥离。
TRUST_LOCAL_PROXY = env.bool('TRUST_LOCAL_PROXY', default=STANDALONE_USE_HTTPS)
if STANDALONE and USE_HTTPS and not STANDALONE_USE_HTTPS:
    USE_HTTPS = False
    warnings.warn(
        'STANDALONE=True 且未设置 STANDALONE_USE_HTTPS=true，已按 HTTP 处理；'
        '若前面有 TLS 终止请显式开启该开关。',
        RuntimeWarning,
    )
PROJECT_NAME = env('PROJECT_NAME', default=BASE_DIR.name)


# ===================== 🌐 访问与安全 =====================
# HOSTS 可写 host 或 host:port（例如 10.1.0.90:8800）
_raw_hosts = env.list('HOSTS', default=[])
_raw_hosts = list(dict.fromkeys(['localhost', '127.0.0.1', *_raw_hosts]))
# ALLOWED_HOSTS 不带端口；CSRF_TRUSTED_ORIGINS 保留端口。
# 解析端口时区分 IPv4(host:port) 与 IPv6([::1]:port)，避免把 [::1] 切成 '['。
def _host_without_port(host):
    host = host.strip()
    if host.startswith('['):
        return host[1:host.index(']')] if ']' in host else host
    if host.count(':') == 1:
        return host.split(':', 1)[0]
    return host  # 纯 IPv6 无方括号时不含端口，保持原样

ALLOWED_HOSTS = sorted({_host_without_port(h) for h in _raw_hosts})
# DEBUG 同时放开 http/https 便于本地开发；非 DEBUG 时按 USE_HTTPS 收紧，
# 避免生产 HTTPS 还额外信任明文 http:// 来源。
if DEBUG:
    schemes = ['https', 'http']
elif USE_HTTPS:
    schemes = ['https']
else:
    schemes = ['http']
CSRF_TRUSTED_ORIGINS = [
    f'{scheme}://{host}'
    for host in _raw_hosts
    for scheme in schemes
]
CSRF_COOKIE_SECURE = USE_HTTPS
SESSION_COOKIE_SECURE = USE_HTTPS
# 原生 Django Admin 不使用 iframe，恢复 Django 默认的严格策略。
# 派生项目确有内嵌页面时再用环境变量覆盖为 SAMEORIGIN。
X_FRAME_OPTIONS = env('X_FRAME_OPTIONS', default='DENY')
# 派生项目若已有前端传 X-CSRF-Token，改这里即可零改代码对齐（用 HTTP_ 前缀）。
CSRF_HEADER_NAME = env('CSRF_HEADER_NAME', default='HTTP_X_CSRFTOKEN')
# Docker(Nginx) 或裸机 + 本机反代时信任 X-Forwarded-Proto；
# 裸机直连不信任任何代理头，避免伪造 https 标记与 IP。
SECURE_PROXY_SSL_HEADER = (
    ('HTTP_X_FORWARDED_PROTO', 'https')
    if (not STANDALONE or TRUST_LOCAL_PROXY)
    else None
)

# 真实 IP 解析策略：
#   Docker：Nginx 覆盖 X-Forwarded-For 为单个 $remote_addr，链中没有代理条目 → proxy_count=0
#   裸机  ：RealIPMiddleware 在 TRUST_LOCAL_PROXY 时从本机反代头解析并写回 REMOTE_ADDR，
#           其余情况只信 REMOTE_ADDR，因此这里始终按 REMOTE_ADDR 读取归一化结果。
IPWARE_HEADER_ORDER = ('REMOTE_ADDR',) if STANDALONE else ('HTTP_X_FORWARDED_FOR', 'REMOTE_ADDR')
IPWARE_PROXY_COUNT = 0
AXES_IPWARE_META_PRECEDENCE_ORDER = list(IPWARE_HEADER_ORDER)

AUTH_USER_MODEL = 'accounts.User'
# 模板只有 admin，没有 Django 默认的 accounts/profile 页面。
# 不设置 LOGIN_REDIRECT_URL 会导致登录成功后跳到 /accounts/profile/ 404。
LOGIN_URL = '/admin/login/'
LOGIN_REDIRECT_URL = '/admin/'
LOGOUT_REDIRECT_URL = '/admin/login/'


# ===================== 📦 应用与中间件 =====================
# 四段式显式分组：自研 App 一律使用完整 AppConfig 路径，禁止裸 app 标签。
# 依赖方向见 docs/PROJECT_STRUCTURE.md（L0 配置 → L1 基础设施 → L2 平台 → L3 业务）。
DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

THIRD_PARTY_APPS = [
    'axes',
]
# django_celery_beat 只在 Docker 全家桶模式注册；裸机模式不暴露定时任务菜单
if not STANDALONE:
    THIRD_PARTY_APPS.append('django_celery_beat')

BASE_APPS = [
    'accounts.apps.AccountsConfig',
    'common.apps.CommonConfig',
    'audit.apps.AuditConfig',
    'jobs.apps.JobsConfig',
]

# 派生项目的业务 App 统一登记到这里（完整 AppConfig 路径），不要改上面四段。
BUSINESS_APPS = []

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + BASE_APPS + BUSINESS_APPS

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # WhiteNoise 替代 Nginx 托管 /static/，DEBUG=False 也不丢样式
    'whitenoise.middleware.WhiteNoiseMiddleware',
    # 必须在 AxesMiddleware / AuditContextMiddleware 之前修正 REMOTE_ADDR
    'common.middleware.real_ip.RealIPMiddleware',
    # 请求级审计上下文（request_id / request 对象），ContextVar 实现；仅 WSGI，与 middleware.py 声明一致
    'audit.middleware.AuditContextMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # Axes 官方文档要求放最后：它只在响应阶段改写锁定响应
    'axes.middleware.AxesMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'],
    'APP_DIRS': True,
    'OPTIONS': {
        'context_processors': [
            'django.template.context_processors.debug',
            'django.template.context_processors.request',
            'django.contrib.auth.context_processors.auth',
            'django.contrib.messages.context_processors.messages',
        ],
    },
}]


# ===================== 🌏 国际化 =====================
LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ===================== 🗄️ 数据库：SQLite(WAL) / PostgreSQL =====================
if STANDALONE:
    DATA_DIR = _runtime_dir('DATA_DIR', 'data')
    _ensure_dir(DATA_DIR, 'DATA_DIR')
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': DATA_DIR / 'db.sqlite3',
            'OPTIONS': {
                'timeout': 20,
                # Django 5.1+：SQLite 立即事务，显著减少 "database is locked"
                'transaction_mode': 'IMMEDIATE',
                # PRAGMA journal_mode=WAL 由 common.apps 的 connection_created 信号设置，
                # SQLite 后端不支持 OPTIONS['init_command']（那是 MySQL 的参数）。
            },
        }
    }
else:
    POSTGRES_HOST = env('POSTGRES_HOST', default='db' if IN_DOCKER else 'localhost')
    POSTGRES_PORT = env.int('POSTGRES_PORT', default=5432)
    POSTGRES_USER = env('POSTGRES_USER', default='postgres')
    POSTGRES_PASSWORD = env('POSTGRES_PASSWORD', default='Postgres1234')
    POSTGRES_DB = env('POSTGRES_DB', default='db')
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': POSTGRES_DB,
            'USER': POSTGRES_USER,
            'PASSWORD': POSTGRES_PASSWORD,
            'HOST': POSTGRES_HOST,
            'PORT': POSTGRES_PORT,
            'CONN_MAX_AGE': 600,
            'CONN_HEALTH_CHECKS': True,
        }
    }


# ===================== 🚀 缓存 / Session / Celery =====================
if STANDALONE:
    STANDALONE_CACHE = env('STANDALONE_CACHE', default='locmem').strip().lower()
    if STANDALONE_CACHE == 'file':
        CACHE_DIR = _runtime_dir('CACHE_DIR', 'data/cache')
        _ensure_dir(CACHE_DIR, 'CACHE_DIR')
        CACHES = {
            'default': {
                'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
                'LOCATION': str(CACHE_DIR),
                'TIMEOUT': 300,
            }
        }
    else:
        CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
    SESSION_ENGINE = 'django.contrib.sessions.backends.db'
    # 无 Redis：Celery 用内存 broker + 同步执行，代码里的 .delay() 依旧可用
    CELERY_BROKER_URL = 'memory://'
    CELERY_RESULT_BACKEND = 'cache+memory://'
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = False
else:
    REDIS_HOST = env('REDIS_HOST', default='redis' if IN_DOCKER else 'localhost')
    REDIS_PORT = env.int('REDIS_PORT', default=6379)
    REDIS_PASSWORD = env('REDIS_PASSWORD', default='Redis1234')
    REDIS_DB = 0
    _redis_auth = f':{quote_plus(REDIS_PASSWORD)}@' if REDIS_PASSWORD else ''
    REDIS_URL = f'redis://{_redis_auth}{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}'
    CELERY_BROKER_DB = 1
    CELERY_RESULT_BACKEND_DB = 2
    CELERY_BROKER_URL = f'redis://{_redis_auth}{REDIS_HOST}:{REDIS_PORT}/{CELERY_BROKER_DB}'
    CELERY_RESULT_BACKEND = f'redis://{_redis_auth}{REDIS_HOST}:{REDIS_PORT}/{CELERY_RESULT_BACKEND_DB}'
    CACHES = {
        'default': {
            'BACKEND': 'django_redis.cache.RedisCache',
            'LOCATION': REDIS_URL,
            'OPTIONS': {
                'CLIENT_CLASS': 'django_redis.client.DefaultClient',
                'SOCKET_CONNECT_TIMEOUT': 5,
                'SOCKET_TIMEOUT': 5,
            },
        }
    }
    SESSION_ENGINE = 'django.contrib.sessions.backends.cached_db'

CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TIME_LIMIT = 300
# 裸机模式任务线程池上限：并发写 SQLite 时避免 database is locked。
JOBS_MAX_WORKERS = env.int('JOBS_MAX_WORKERS', default=2)
SESSION_COOKIE_AGE = env.int('SESSION_COOKIE_AGE', default=1200)


# ===================== 🔐 密码校验 & Axes 防爆破 =====================
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]
# 锁定阈值与冷却时间可环境变量化：默认 5 次 / 60 分钟，与原硬编码一致。
AXES_FAILURE_LIMIT = env.int('AXES_FAILURE_LIMIT', default=5)
AXES_COOLOFF_MINUTES = env.int('AXES_COOLOFF_MINUTES', default=60)
if AXES_COOLOFF_MINUTES <= 0:
    raise ImproperlyConfigured('AXES_COOLOFF_MINUTES 必须为正整数')
AXES_COOLOFF_TIME = timedelta(minutes=AXES_COOLOFF_MINUTES)
AXES_LOCKOUT_PARAMETERS = [['ip_address', 'username']]
AXES_RESET_ON_SUCCESS = True
AXES_ENABLE_ADMIN = True
AXES_HTTP_RESPONSE_CODE = 403
AXES_CACHE = 'default'
AXES_IPWARE_PROXY_COUNT = IPWARE_PROXY_COUNT
# 锁定响应同时兼容 admin 表单登录与前端 JSON API（见 common/utils/axes.py）
AXES_LOCKOUT_CALLABLE = 'common.utils.axes.axes_lockout_response'

# ===================== 📝 审计 =====================
AUDIT_RETENTION_DAYS = env.int('AUDIT_RETENTION_DAYS', default=180)
# 无 request、未登录时的操作人快照名（系统任务/后台线程写审计用）。
# 默认留空，不在日志页制造 anonymous 伪操作人；需要时由派生项目显式配置，
# 例如 AUDIT_FALLBACK_ACTOR='admin'。
AUDIT_FALLBACK_ACTOR = env('AUDIT_FALLBACK_ACTOR', default='')
# 认证信号自动捕获的事件集合；默认全部开启。
# 支持逗号分隔字符串（可走 .env）或 tuple/list：
#   AUDIT_CAPTURE_EVENTS='logout,login_failed,lockout'   （.env）
#   AUDIT_CAPTURE_EVENTS=('logout', 'login_failed', 'lockout')  （settings.py）
# 业务侧自己写同类事件时，去掉对应项避免双写。
AUDIT_CAPTURE_EVENTS = env('AUDIT_CAPTURE_EVENTS', default='login,logout,login_failed,lockout')


# ===================== 📁 静态 / 媒体 / 上传 =====================
# 允许 compose 通过环境变量统一覆盖路径；原生 Admin 用默认 StaticFilesStorage。
STATIC_ROOT = _runtime_dir('STATIC_ROOT', 'staticfiles')
MEDIA_ROOT = _runtime_dir('MEDIA_ROOT', 'media')
# 项目自带的公共静态资源（例如 Logo）放这里，collectstatic 后由
# Docker(Nginx) 与裸机(WhiteNoise) 两种模式的 /static/ 统一提供。
# 这是源码内的只读输入目录，不随 RUNTIME_DIR 重定向。
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_URL = '/static/'
MEDIA_URL = '/media/'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    # CompressedStaticFilesStorage 生成 .gz/.br 但不改文件名，
    # 不像 ManifestStaticFilesStorage 那样因漏引用文件在运行时 500。
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}
# best-effort 预建（失败只告警，真正预建交给启动入口）。
# static/ 也包含在内：即便使用者删掉 static/img/.gitkeep，首次运行也不会触发 staticfiles.W004。
for _p in (STATIC_ROOT, MEDIA_ROOT, BASE_DIR / 'static'):
    _ensure_dir(_p, str(_p))

MAX_UPLOAD_MB = env.int('MAX_UPLOAD_MB', default=50)
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_MB * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_MB * 1024 * 1024


# ===================== 📝 日志 =====================
# Docker：只打 stdout/stderr，由 compose 的 json-file 轮转，避免 7 个进程
#         同时切割同一个 TimedRotatingFileHandler 造成丢日志/FileNotFoundError。
# 裸机  ：单进程 Waitress，保留按天轮转文件便于本地排查。
LOG_DIR = _runtime_dir('LOG_DIR', 'logs')
_ensure_dir(LOG_DIR, 'LOG_DIR')
LOG_LEVEL = 'DEBUG' if DEBUG else 'INFO'
LOG_FILE_LEVEL = 'INFO' if DEBUG else 'WARNING'
LOG_RETENTION_DAYS = env.int('LOG_RETENTION_DAYS', default=90)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'dev': {
            '()': 'colorlog.ColoredFormatter',
            'format': '%(log_color)s%(asctime)s [%(levelname)s] %(name)s:%(lineno)d%(reset)s - %(message)s',
            'log_colors': {
                'DEBUG': 'cyan', 'INFO': 'green', 'WARNING': 'yellow',
                'ERROR': 'red', 'CRITICAL': 'bold_red',
            },
        },
        'prod': {
            '()': 'pythonjsonlogger.json.JsonFormatter',
            'format': '%(asctime)s %(name)s %(levelname)s %(message)s %(pathname)s %(lineno)d %(funcName)s',
            'static_fields': {'project': PROJECT_NAME},
        },
        'file': {
            'format': '%(asctime)s [%(levelname)s] %(name)s:%(lineno)d - %(message)s',
            'datefmt': '%Y-%m-%d %H:%M:%S',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'dev' if DEBUG else 'prod',
            'stream': sys.stdout,
            'level': LOG_LEVEL,
        },
    },
}

# 文件 handler 只在裸机模式注册：Docker 下 dictConfig 仍会实例化
# 未在 handlers 声明的类，白白创建 TimedRotatingFileHandler 线程与文件句柄。
if not IN_DOCKER:
    LOGGING['handlers'].update({
        'app_file': {
            'class': 'logging.handlers.TimedRotatingFileHandler',
            'formatter': 'file',
            'filename': LOG_DIR / 'app.log',
            'when': 'midnight', 'interval': 1,
            'backupCount': LOG_RETENTION_DAYS,
            'encoding': 'utf-8', 'level': LOG_FILE_LEVEL, 'delay': True,
        },
        'error_file': {
            'class': 'logging.handlers.TimedRotatingFileHandler',
            'formatter': 'file',
            'filename': LOG_DIR / 'error.log',
            'when': 'midnight', 'interval': 1,
            'backupCount': LOG_RETENTION_DAYS,
            'encoding': 'utf-8', 'level': 'ERROR', 'delay': True,
        },
        'django_file': {
            'class': 'logging.handlers.TimedRotatingFileHandler',
            'formatter': 'file',
            'filename': LOG_DIR / 'django.log',
            'when': 'midnight', 'interval': 1,
            'backupCount': LOG_RETENTION_DAYS,
            'encoding': 'utf-8',
            'level': 'INFO' if DEBUG else 'WARNING', 'delay': True,
        },
    })

if IN_DOCKER:
    _root_handlers = ['console']
    _django_handlers = ['console']
    _accounts_handlers = ['console']
else:
    _root_handlers = ['console', 'app_file', 'error_file']
    _django_handlers = ['console', 'django_file']
    _accounts_handlers = ['console', 'app_file', 'error_file']

LOGGING['root'] = {'handlers': _root_handlers, 'level': LOG_LEVEL}
LOGGING['loggers'] = {
    'django': {
        'handlers': _django_handlers,
        'level': 'INFO' if DEBUG else 'WARNING',
        'propagate': False,
    },
    'django.db.backends': {
        'handlers': ['console'] if DEBUG else [],
        'level': 'DEBUG' if DEBUG else 'CRITICAL',
        'propagate': False,
    },
    'accounts': {'handlers': _accounts_handlers, 'level': 'DEBUG', 'propagate': False},
}


# ===================== 📧 邮件：默认关闭，彻底解耦启动 =====================
EMAIL_ENABLED = env.bool('EMAIL_ENABLED', default=False)
EMAIL_PROTOCOL = env.str('EMAIL_PROTOCOL', default='ssl').strip().lower()
VALID_PROTOCOLS = {'ssl', 'tls', 'none'}
if EMAIL_PROTOCOL not in VALID_PROTOCOLS:
    raise ImproperlyConfigured(f"EMAIL_PROTOCOL 必须是 {VALID_PROTOCOLS} 之一，当前值: '{EMAIL_PROTOCOL}'")

if EMAIL_ENABLED:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_HOST = env('EMAIL_HOST', default='')
    EMAIL_PORT = env.int('EMAIL_PORT', default=465)
    EMAIL_HOST_USER = env('EMAIL_HOST_USER', default='')
    EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', default='')
    if not EMAIL_HOST or not EMAIL_HOST_USER or not EMAIL_HOST_PASSWORD:
        raise ImproperlyConfigured(
            'EMAIL_ENABLED=True 时必须同时设置 EMAIL_HOST / EMAIL_HOST_USER / EMAIL_HOST_PASSWORD'
        )
    EMAIL_USE_SSL = EMAIL_PROTOCOL == 'ssl'
    EMAIL_USE_TLS = EMAIL_PROTOCOL == 'tls'
    DEFAULT_FROM_EMAIL = EMAIL_HOST_USER
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
    EMAIL_HOST = ''
    EMAIL_PORT = 25
    EMAIL_HOST_USER = ''
    EMAIL_HOST_PASSWORD = ''
    EMAIL_USE_SSL = False
    EMAIL_USE_TLS = False
    DEFAULT_FROM_EMAIL = f'noreply@{ALLOWED_HOSTS[0] if ALLOWED_HOSTS else "localhost"}'


# ===================== 🛡️ 生产环境启动拦截 =====================
def _is_placeholder(value):
    """示例 .env 中的占位符一律视为未配置（低成本判定，不引入密钥管理组件）。"""
    return not value or 'CHANGE_ME' in value.upper() or value.startswith('django-insecure')


if not DEBUG:
    if _is_placeholder(SECRET_KEY):
        raise ImproperlyConfigured(
            '生产环境 SECRET_KEY 必须替换为独立随机值，禁止空值 / django-insecure 前缀 / CHANGE_ME 占位符！'
        )
    if DJANGO_ADMIN_PASSWORD and _is_placeholder(DJANGO_ADMIN_PASSWORD):
        raise ImproperlyConfigured(
            '生产环境 DJANGO_ADMIN_PASSWORD 禁止 CHANGE_ME 占位符；'
            '留空表示不自动创建超级用户，请用 ./start.sh superuser 手动创建。'
        )
    if '*' in ALLOWED_HOSTS:
        raise ImproperlyConfigured('生产环境 ALLOWED_HOSTS 禁止使用 * ！')
    if not STANDALONE:
        if (
            _is_placeholder(POSTGRES_PASSWORD)
            or _is_placeholder(REDIS_PASSWORD)
            or POSTGRES_PASSWORD == 'Postgres1234'
            or REDIS_PASSWORD == 'Redis1234'
        ):
            raise ImproperlyConfigured(
                '生产环境 POSTGRES_PASSWORD / REDIS_PASSWORD 禁止使用 '
                'CHANGE_ME 占位符或默认弱口令 Postgres1234 / Redis1234，请先修改 .env！'
            )
    if not USE_HTTPS:
        warnings.warn(
            'USE_HTTPS=false 时 Cookie 不带 Secure 标志，仅建议内网裸机 HTTP 使用；'
            '公网环境请显式设置 USE_HTTPS=true 并配置 HTTPS。',
            RuntimeWarning,
        )
