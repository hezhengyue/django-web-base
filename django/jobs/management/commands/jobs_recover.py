"""把进程重启/部署更新时遗留的僵尸 running 任务标记为 failed。

    python manage.py jobs_recover --dry-run
    python manage.py jobs_recover
"""
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from jobs.models import Job


class Command(BaseCommand):
    help = '将异常中断遗留的 running 任务标记为 failed（默认全量）'

    def add_arguments(self, parser):
        parser.add_argument(
            '--older-than-minutes', type=int, default=0,
            help='只处理运行超过 N 分钟的任务，默认 0 表示全部 running',
        )
        parser.add_argument('--dry-run', action='store_true', help='只统计不修改')

    def handle(self, *args, **options):
        qs = Job.objects.filter(status='running')
        minutes = options['older_than_minutes']
        if minutes < 0:
            raise CommandError('--older-than-minutes 不能为负数')
        if minutes > 0:
            qs = qs.filter(started_at__lt=timezone.now() - timedelta(minutes=minutes))
        count = qs.count()
        if options['dry_run']:
            self.stdout.write(f'[dry-run] 发现 {count} 个僵尸任务')
            return
        now = timezone.now()
        recovered = 0
        for job in qs.iterator():
            job.status = 'failed'
            job.error_message = '进程异常中断，任务被恢复命令标记为失败'
            job.finished_at = now
            job.save(update_fields=['status', 'error_message', 'finished_at', 'updated_at'])
            job.logs.create(level='error', message=job.error_message)
            recovered += 1
        self.stdout.write(self.style.SUCCESS(f'已恢复 {recovered} 个僵尸任务'))
