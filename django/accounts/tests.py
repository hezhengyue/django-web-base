"""accounts App 单测：登录跳转与账户邮件业务。"""
from unittest.mock import Mock, patch

from django.conf import settings
from django.test import TestCase

from accounts.emails import generate_secure_password, send_temp_password_email


class EmailTest(TestCase):
    """模板测试：不发送真实邮件，也不使用任何个人邮箱。"""

    def test_send_password_email(self):
        password = generate_secure_password()

        with patch(
            'accounts.emails.send_password_email_task.delay',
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
