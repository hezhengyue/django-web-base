# config/urls.py
from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import SuspiciousFileOperation
from django.http import Http404
from django.urls import path,include
from django.http import JsonResponse
from django.shortcuts import redirect
from django.conf import settings
from django.conf.urls.static import static
from django.db import connection
from django.views.static import serve as static_serve

def health_check(request):
    """健康检查端点：检查 Web 与数据库真实连通性。

    不能用 connection.ensure_connection() 单独判断：它只确认连接对象存在，
    对已建立但后端已停的连接仍返回成功，导致 DB 挂了却报 healthy。
    这里执行 SELECT 1 强制一次网络往返，失败即判定不可用。
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        db_ok = True
    except Exception:
        db_ok = False

    return JsonResponse({
        "status": "healthy" if db_ok else "unhealthy",
        "service": getattr(settings, 'PROJECT_NAME', 'unknown'),
        "database": "ok" if db_ok else "unavailable",
    }, status=200 if db_ok else 503)

def root_redirect(request):
    """根路径重定向到 admin"""
    return redirect('/admin/')


@staff_member_required
def media_download(request, path):
    """
    带权限校验的媒体文件访问。

    Docker 与裸机共用同一个视图；django.views.static.serve 内部用 safe_join
    拦截 ../ 目录穿越。匿名/非 staff 会被重定向到 admin 登录页。
    """
    try:
        return static_serve(
            request,
            path,
            document_root=str(settings.MEDIA_ROOT),
            show_indexes=False,
        )
    except SuspiciousFileOperation as exc:
        # static.serve 内部的 safe_join 会直接抛 SuspiciousFileOperation；
        # 转成 404，避免把绝对路径/目录结构暴露给客户端。
        raise Http404('Invalid media path') from exc


urlpatterns = [
    path('', root_redirect, name='root'),
    path('admin/', admin.site.urls),
    path('health/', health_check, name='health'),
    path('media/<path:path>', media_download, name='media-download'),
    path('jobs/', include('jobs.urls')),
]

if settings.DEBUG:
    # 媒体文件统一走上面的鉴权视图，DEBUG 下也不再裸奔。
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
