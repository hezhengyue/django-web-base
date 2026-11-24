"""账户邮件业务入口：临时密码生成与异步投递。

底层发信能力在 common/email/sender.py，异步任务在 accounts/tasks.py。
本模块只负责账户语义的业务组装，不直接调用 Django send_mail。
"""
import secrets

from .tasks import send_password_email_task


def generate_secure_password(length=10):
    """生成含大小写字母 + 数字的随机密码。"""
    chars = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    while True:
        pwd = ''.join(secrets.choice(chars) for _ in range(length))
        if (
            any(c.isupper() for c in pwd)
            and any(c.islower() for c in pwd)
            and any(c.isdigit() for c in pwd)
        ):
            return pwd


def send_temp_password_email(user_email: str, password: str, username: str = ''):
    """投递临时密码邮件任务，返回 task_id；邮箱为空时直接返回 None。"""
    if not user_email:
        return None
    task = send_password_email_task.delay(
        user_email=user_email,
        password=password,
        username=username,
    )
    return task.id
