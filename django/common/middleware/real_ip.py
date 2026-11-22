"""统一真实 IP 解析。

Docker 模式：Nginx 覆盖 X-Forwarded-For 为单个 $remote_addr，客户端自带的
             X-Forwarded-For 会被丢弃，因此只信任该头 + REMOTE_ADDR。
裸机模式  ：没有反向代理，直接读 REMOTE_ADDR，天然不可伪造。
"""

from django.conf import settings
from django.utils.deprecation import MiddlewareMixin
from ipware import get_client_ip


class RealIPMiddleware(MiddlewareMixin):

    def process_request(self, request):
        ip = None

        if not getattr(settings, 'STANDALONE', False):
            ip, _is_routable = get_client_ip(
                request,
                proxy_count=getattr(settings, 'IPWARE_PROXY_COUNT', 0),
                proxy_order='left-most',
                request_header_order=tuple(
                    getattr(settings, 'IPWARE_HEADER_ORDER', ('REMOTE_ADDR',))
                ),
            )

        ip = ip or request.META.get('REMOTE_ADDR') or '0.0.0.0'
        request._real_ip = ip
        # Axes / Auditlog / 业务代码统一从 REMOTE_ADDR 取真实 IP
        request.META['REMOTE_ADDR'] = ip


def get_client_real_ip(request):
    return getattr(request, '_real_ip', request.META.get('REMOTE_ADDR', '0.0.0.0'))
