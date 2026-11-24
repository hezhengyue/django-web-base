"""底层发信能力：只封装 Django send_mail，不带任何业务语义或文案。

业务邮件（如 accounts 的临时密码邮件）自行组装主题/正文，再调用本模块。
是否异步由调用方决定：轻量系统级异步用 Celery shared_task，
可观测/可重试的业务任务走 jobs + JobService.dispatch。
"""
from django.conf import settings
from django.core.mail import send_mail


def send_email_message(
    subject,
    message,
    recipient_list,
    html_message=None,
    fail_silently=False,
):
    """同步发出一封邮件，返回 send_mail 的结果。"""
    return send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=list(recipient_list),
        html_message=html_message,
        fail_silently=fail_silently,
    )
