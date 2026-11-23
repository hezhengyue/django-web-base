"""审计后台：AuditModelAdmin 供业务 Admin 继承；AuditLogAdmin 严格只读。"""
from django.contrib import admin

from .models import AuditLog
from .services import audit_log, export_audit_csv
from .utils import model_to_changes, object_info


class AuditModelAdmin(admin.ModelAdmin):
    """业务 ModelAdmin 基类：自动记录 create/update/delete/bulk_delete。

    用法：
        from audit.admin import AuditModelAdmin

        @admin.register(MyModel)
        class MyModelAdmin(AuditModelAdmin):
            audit_exclude_fields = ('password', 'secret')
    """

    audit_exclude_fields = ('password', 'last_login')
    audit_module = None

    def _module_name(self):
        return str(self.audit_module or self.model._meta.verbose_name)

    def save_model(self, request, obj, form, change):
        changed = list(getattr(form, 'changed_data', []) or [])
        old_obj = None
        if change and obj.pk:
            old_obj = type(obj)._default_manager.filter(pk=obj.pk).first()
        super().save_model(request, obj, form, change)

        module = self._module_name()
        action = 'update' if change else 'create'
        audit_log(
            request=request, action=action, module=module, instance=obj,
            changes=model_to_changes(old_obj, obj, changed, self.audit_exclude_fields),
            message=f'{action} {self.model._meta.verbose_name}',
            extra={'admin': True},
        )
        if not change:
            return
        if 'password' in changed:
            audit_log(
                request=request, action='password_change', module='安全事件',
                instance=obj, message='密码被修改', event_type='security',
                extra={'admin': True},
            )
        permission_fields = {'groups', 'user_permissions', 'is_superuser', 'is_staff', 'is_active'}
        if permission_fields.intersection(changed):
            audit_log(
                request=request, action='permission_change', module='安全事件',
                instance=obj, message='权限被修改', event_type='security',
                extra={'admin': True, 'fields': sorted(permission_fields.intersection(changed))},
            )

    def delete_model(self, request, obj):
        object_type, object_id, object_repr = object_info(obj)
        module = self._module_name()
        super().delete_model(request, obj)
        audit_log(
            request=request, action='delete', module=module,
            object_type=object_type, object_id=object_id, object_repr=object_repr,
            message=f'delete {self.model._meta.verbose_name}', extra={'admin': True},
        )

    def delete_queryset(self, request, queryset):
        module = self._module_name()
        snapshots = [object_info(obj) for obj in queryset]
        super().delete_queryset(request, queryset)
        audit_log(
            request=request, action='bulk_delete', module=module,
            message=f'批量删除 {len(snapshots)} 条',
            extra={
                'admin': True,
                'count': len(snapshots),
                'objects': [
                    {'object_type': t, 'object_id': i, 'object_repr': r}
                    for t, i, r in snapshots[:50]
                ],
            },
        )


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """审计记录后台：只读 + 筛选 + 分页，不允许任何人改历史。"""

    list_display = (
        'created_at', 'actor_name', 'action', 'module',
        'object_repr', 'remote_addr', 'short_message',
    )
    list_filter = ('action', 'module', 'created_at')
    search_fields = (
        'actor_name', 'action', 'module', 'object_type',
        'object_id', 'object_repr', 'message', 'request_id', 'remote_addr',
    )
    date_hierarchy = 'created_at'
    ordering = ('-created_at',)
    list_per_page = 50
    readonly_fields = [field.name for field in AuditLog._meta.fields]
    actions = ['export_selected_csv']

    @admin.action(description='导出选中记录为 CSV')
    def export_selected_csv(self, request, queryset):
        return export_audit_csv(queryset)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('actor')

    @admin.display(description='操作描述')
    def short_message(self, obj):
        return obj.message[:80] + ('…' if len(obj.message) > 80 else '')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
