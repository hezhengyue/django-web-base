"""账户相关异步任务：临时密码邮件。

Celery 通过 config/celery.py 的 autodiscover_tasks() 自动发现本模块。
邮件业务文案属于账户域，放在 accounts 而不是 common/email（后者只做底层发信）。
"""
import logging
from html import escape

from celery import shared_task

from common.email.sender import send_email_message

logger = logging.getLogger(__name__)


@shared_task(bind=True)
def send_password_email_task(self, user_email: str, password: str, username: str = ''):
    """异步发送临时密码邮件（单次执行，无重试）。"""
    safe_username = escape(username or '用户')
    safe_password = escape(password)

    subject = '【系统通知】您的初始密码已生成'
    message = (
        f'您好 {username or "用户"}，\n\n您的临时登录密码为：{password}\n\n'
        '为保障安全，请在首次登录后立即修改密码。'
    )
    html_message = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: auto; padding: 20px;">
        <h2>您好 {safe_username}，</h2>
        <p>您的临时登录密码已生成：</p>
        <div style="background: #f4f4f4; padding: 15px; font-size: 24px; font-weight: bold; letter-spacing: 2px; border-radius: 5px; text-align: center;">
            {safe_password}
        </div>
        <p style="color: #666; font-size: 14px; margin-top: 20px;">
            ⚠️ 为保障账户安全，请在首次登录后立即修改密码。<br>
            如非本人操作，请忽略此邮件或联系客服。
        </p>
    </div>
    """

    try:
        send_email_message(
            subject, message, [user_email],
            html_message=html_message, fail_silently=False,
        )
        logger.info('异步邮件发送成功: %s', user_email)
        return True
    except Exception as exc:
        # 失败只记日志，不重试：临时密码由业务侧重置，重试只会重复投递旧凭据。
        logger.error('邮件发送失败 %s: %s', user_email, exc, exc_info=True)
        return False
