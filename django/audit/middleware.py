"""请求级审计上下文。

ContextVar 实现：Waitress 同步线程池与 ASGI 异步任务都不会串上下文。
业务代码在拿不到 request 时，audit_log() 会从这里回退读取当前请求。
"""
import uuid
from contextvars import ContextVar

from django.utils.deprecation import MiddlewareMixin

_current_request = ContextVar('audit_current_request', default=None)
_SAFE_CHARS = frozenset(
    'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.'
)


def get_current_request():
    return _current_request.get()


class AuditContextMiddleware(MiddlewareMixin):

    def process_request(self, request):
        request_id = (request.META.get('HTTP_X_REQUEST_ID') or '').strip()
        if (
            not request_id
            or len(request_id) > 64
            or any(ch not in _SAFE_CHARS for ch in request_id)
        ):
            request_id = uuid.uuid4().hex[:16]
        request.audit_request_id = request_id
        request._audit_ctx_token = _current_request.set(request)
        return None

    def _reset(self, request):
        token = getattr(request, '_audit_ctx_token', None)
        if token is not None:
            _current_request.reset(token)
            request._audit_ctx_token = None

    def process_response(self, request, response):
        self._reset(request)
        try:
            response.setdefault('X-Request-ID', getattr(request, 'audit_request_id', ''))
        except Exception:
            pass
        return response

    def process_exception(self, request, exception):
        self._reset(request)
        return None
