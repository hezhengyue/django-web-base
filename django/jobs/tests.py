# jobs/tests.py
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from jobs.admin import JobAdmin, JobLogAdmin
from jobs.models import Job, JobLog
from jobs.services.job_service import JobService


class JobServiceTest(TestCase):
    """创建/状态流转必须更新 updated_at（auto_now 依赖 update_fields）。"""

    def test_create_and_lifecycle_updates_updated_at(self):
        job = JobService.create('mail', '测试任务', {'to': 'a@example.com'})
        self.assertEqual(job.status, 'pending')
        self.assertEqual(job.payload, {'to': 'a@example.com'})
        original = job.updated_at

        JobService.start(job)
        job.refresh_from_db()
        self.assertEqual(job.status, 'running')
        self.assertIsNotNone(job.started_at)
        self.assertGreater(job.updated_at, original)

        started = job.updated_at
        JobService.progress(job, 5, 10)
        job.refresh_from_db()
        self.assertEqual(job.progress, 50)
        self.assertGreater(job.updated_at, started)

        progressed = job.updated_at
        JobService.success(job, {'sent': 1})
        job.refresh_from_db()
        self.assertEqual(job.status, 'success')
        self.assertEqual(job.result, {'sent': 1})
        self.assertIsNotNone(job.finished_at)
        self.assertGreater(job.updated_at, progressed)

    def test_failed_updates_updated_at_and_writes_log(self):
        job = JobService.create('mail', '失败任务')
        JobService.failed(job, 'boom')
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertEqual(job.error_message, 'boom')
        self.assertTrue(job.logs.filter(level='error').exists())

    def test_dispatch_sync_mode_runs_execute(self):
        job = JobService.create('mail', '同步任务')
        with self.settings(JOBS_SYNC_IN_TESTS=True):
            called = []
            original = JobService.execute_job

            def fake_execute(job_id):
                called.append(job_id)

            try:
                JobService.execute_job = staticmethod(fake_execute)
                JobService.dispatch(job)
            finally:
                JobService.execute_job = original
        self.assertEqual(called, [job.id])


class JobViewPermissionTest(TestCase):
    """任务详情与日志接口只允许 staff。"""

    def setUp(self):
        User = get_user_model()
        self.job = Job.objects.create(job_type='mail', name='任务')
        JobLog.objects.create(job=self.job, level='info', message='第一条')
        self.detail_url = reverse('job_detail', args=[self.job.id])
        self.logs_url = reverse('job_logs', args=[self.job.id])
        self.normal = User.objects.create_user('viewer', password='pass12345')

    def test_anonymous_redirected_to_admin_login(self):
        for url in (self.detail_url, self.logs_url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn('/admin/login/', response['Location'])

    def test_non_staff_redirected(self):
        self.client.force_login(self.normal)
        for url in (self.detail_url, self.logs_url):
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_staff_can_read_detail_and_logs(self):
        User = get_user_model()
        staff = User.objects.create_user('staff', password='pass12345', is_staff=True)
        self.client.force_login(staff)

        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        for field in ('started_at', 'finished_at', 'updated_at'):
            self.assertIn(field, data)

        response = self.client.get(self.logs_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['logs']), 1)

        last_id = JobLog.objects.latest('id').id
        JobLog.objects.create(job=self.job, level='info', message='第二条')
        response = self.client.get(self.logs_url, {'after_id': last_id})
        self.assertEqual([row['message'] for row in response.json()['logs']], ['第二条'])


class JobAdminReadOnlyTest(TestCase):
    """Job / JobLog 管理页只读，防止构造 POST 改任务状态。"""

    def test_admin_permissions_are_read_only(self):
        for admin_cls, model in ((JobAdmin, Job), (JobLogAdmin, JobLog)):
            admin = admin_cls(model, None)
            self.assertFalse(admin.has_add_permission(None))
            self.assertFalse(admin.has_change_permission(None))
            self.assertFalse(admin.has_delete_permission(None))
