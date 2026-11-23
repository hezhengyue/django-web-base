# jobs/views.py

from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404

from jobs.models import Job, JobLog


def _iso(value):
    return value.isoformat() if value is not None else None


@staff_member_required
def job_detail(request, job_id):
    """任务进度轮询接口：仅后台 staff 可访问，防止 result/error_message 泄露。"""
    job = get_object_or_404(Job, id=job_id)

    return JsonResponse({
        'id': job.id,
        'status': job.status,
        'progress': job.progress,
        'current': job.current,
        'total': job.total,
        'result': job.result,
        'error_message': job.error_message,
        'started_at': _iso(job.started_at),
        'finished_at': _iso(job.finished_at),
        'updated_at': _iso(job.updated_at),
    })


@staff_member_required
def job_logs(request, job_id):
    """任务日志增量轮询：?after_id=<int> 只返回该 ID 之后的日志。"""
    job = get_object_or_404(Job, id=job_id)
    queryset = job.logs.all()

    after_id = request.GET.get('after_id')
    if after_id is not None and after_id.isdigit():
        queryset = queryset.filter(id__gt=int(after_id))

    logs = [
        {
            'id': log.id,
            'level': log.level,
            'message': log.message,
            'created_at': _iso(log.created_at),
        }
        for log in queryset
    ]
    return JsonResponse({'job_id': job.id, 'logs': logs})
