"""统一真实 IP 解析。

Docker 模式：Nginx 覆盖 X-Forwarded-For 为单个 $remote_addr，客户端自带的
             X-Forwarded-For 会被丢弃，因此只信任该头 + REMOTE_ADDR。
裸机模式  ：默认直接读 REMOTE_ADDR，天然不可伪造；若前面有本机反代
             （TRUST_LOCAL_PROXY=True），仅当请求确实来自 127.0.0.1/::1 时
             才从 X-Forwarded-For 取第一个合法值，其余情况一律剥离代理头。
             这样 auditlog / Axes 不会记录伪造 IP，业务也无需自己写 client_ip()。
"""

import ipaddress

from django.conf import settings
from django.utils.deprecation import MiddlewareMixin
from ipware import get_client_ip

PROXY_HEADERS = (
    'HTTP_X_FORWARDED_FOR',
    'HTTP_X_REAL_IP',
    'HTTP_X_FORWARDED_PORT',
)


def _first_forwarded_for(value):
    """取 X-Forwarded-For 最左侧的合法 IP，取不到返回 None。

    必须做合法性校验：转发头来自本机反代，但值本身仍可能是畸形或伪造的，
    直接写回 REMOTE_ADDR 会污染 Axes / auditlog。
    """
    for candidate in (value or '').split(','):
        candidate = candidate.strip()
        if not candidate:
            continue
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return None


class RealIPMiddleware(MiddlewareMixin):

    def process_request(self, request):
        ip = None

        if getattr(settings, 'STANDALONE', False):
            remote_addr = request.META.get('REMOTE_ADDR')
            trust_local = getattr(settings, 'TRUST_LOCAL_PROXY', False)
            # 只有来自本机反代（回环地址）的请求才允许读转发头；
            # 公网客户端即使伪造 X-Forwarded-For 也走不到这个分支。
            if trust_local and remote_addr in ('127.0.0.1', '::1'):
                ip = _first_forwarded_for(request.META.get('HTTP_X_FORWARDED_FOR'))
            # 无论是否采信，都清空全部代理头，避免下游插件绕过 REMOTE_ADDR。
            for header in PROXY_HEADERS:
                request.META.pop(header, None)
        else:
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
