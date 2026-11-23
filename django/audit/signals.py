"""认证与安全事件接入：登录、退出、失败、Axes 锁定。

只记录事件类型与用户名/IP，绝不记录密码等凭据。
业务侧自己写同类事件时，用 settings.AUDIT_CAPTURE_EVENTS 关掉对应自动捕获，避免双写。
"""
from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import pre_save
from django.dispatch import receiver

from .middleware import get_current_request
from .services import audit_log

ALL_EVENTS = ('login', 'logout', 'login_failed', 'lockout')


def _captures(event):
    configured = getattr(settings, 'AUDIT_CAPTURE_EVENTS', ALL_EVENTS)
    if isinstance(configured, str):
        # 允许 .env 里的逗号分隔字符串；'lockout' 必须解析为 ('lockout',)，
        # 不能按字符拆开导致四个事件全匹配不上。
        configured = [part.strip() for part in configured.split(',') if part.strip()]
    else:
        configured = tuple(configured or ())
    return event in configured


@receiver(user_logged_in, dispatch_uid='audit.user_logged_in')
def on_user_logged_in(sender, request, user, **kwargs):
    if not _captures('login'):
        return
    audit_log(
        request=request, action='login', module='安全事件',
        actor=user, instance=user, message='登录成功', event_type='security',
    )


@receiver(user_logged_out, dispatch_uid='audit.user_logged_out')
def on_user_logged_out(sender, request, user, **kwargs):
    if not _captures('logout'):
        return
    audit_log(
        request=request, action='logout', module='安全事件',
        actor=user, instance=user, message='退出登录', event_type='security',
    )


@receiver(user_login_failed, dispatch_uid='audit.user_login_failed')
def on_user_login_failed(sender, credentials, request=None, **kwargs):
    if not _captures('login_failed'):
        return
    username = ''
    if isinstance(credentials, dict):
        # credentials 里含 password，只读 username。
        username = str(credentials.get('username', '') or '')[:150]
    audit_log(
        request=request, action='login_failed', module='安全事件',
        object_type='User', object_id='', object_repr=username,
        message='登录失败', event_type='security', extra={'username': username},
    )


def _connect_axes_lockout():
    try:
        from axes.signals import user_locked_out
    except Exception:  # Axes 未安装或配置未就绪时静默跳过
        return

    # weak=False：接收者是函数内局部对象，弱引用会在函数返回后被回收。
    @receiver(user_locked_out, dispatch_uid='audit.axes.user_locked_out', weak=False)
    def on_user_locked_out(sender, request, username, ip_address, **kwargs):
        if not _captures('lockout'):
            return
        audit_log(
            request=request, action='lockout', module='安全事件',
            object_type='User', object_repr=str(username or ''),
            remote_addr=str(ip_address or ''), message='账号被锁定',
            event_type='security',
        )


_connect_axes_lockout()


@receiver(pre_save, sender=settings.AUTH_USER_MODEL, dispatch_uid='audit.user.password_change')
def on_user_password_change(sender, instance, **kwargs):
    """监听密码变更：覆盖管理员改他人密码、本人自助改密码、代码 set_password 三条路径。

    Django UserAdmin 编辑页的 password 是只读哈希框，永远不会进 changed_data，
    因此不能靠 save_model 的 form.changed_data 捕获；pre_save 直接比对哈希才可靠。
    """
    if instance.pk is None:
        return
    old = sender._default_manager.filter(pk=instance.pk).only('password').first()
    if old is None or old.password == instance.password:
        return
    request = get_current_request()
    actor = getattr(request, 'user', None) if request is not None else None
    audit_log(
        request=request, action='password_change', module='安全事件',
        actor=actor if actor is not None and getattr(actor, 'is_authenticated', False) else instance,
        instance=instance, message='密码被修改', event_type='security',
        extra={'admin': bool(request is not None and getattr(request, 'path', '').startswith('/admin/'))},
    )
