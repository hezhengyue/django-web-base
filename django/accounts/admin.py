# accounts/admin.py
from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group
from django.utils.translation import gettext_lazy as _

from audit.admin import AuditModelAdmin
from .models import User

admin.site.site_header = _('后台管理')
admin.site.site_title = _('后台管理')
admin.site.index_title = _('控制台')


@admin.register(User)
class UserAdmin(AuditModelAdmin, BaseUserAdmin):
    """原生 Django UserAdmin + 统一审计，不依赖任何第三方 Admin/插件。"""

    audit_exclude_fields = ('password', 'last_login')
    audit_module = '用户管理'

    list_display = ('username', 'email', 'phone', 'is_staff', 'is_active', 'date_joined')
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'groups', 'date_joined')
    search_fields = ('username', 'email', 'phone', 'first_name', 'last_name')
    ordering = ('username',)

    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        (_('Personal info'), {'fields': ('first_name', 'last_name', 'email', 'phone')}),
        (_('Permissions'), {
            'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions'),
        }),
        (_('Important dates'), {'fields': ('last_login', 'date_joined')}),
    )

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'email', 'phone', 'password1', 'password2'),
        }),
    )

    readonly_fields = ('last_login', 'date_joined')

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.base_fields['phone'].required = False
        return form


# django.contrib.auth.admin 已把原生 GroupAdmin 注册到 auth.Group，先注销再注册审计版。
# 列表/搜索/权限选择器（filter_horizontal）行为全部沿用原生 BaseGroupAdmin。
admin.site.unregister(Group)


@admin.register(Group)
class GroupAdmin(AuditModelAdmin, BaseGroupAdmin):
    """原生 GroupAdmin + 统一审计：用户组改名记业务更新，权限项增删记安全事件。"""

    audit_exclude_fields = ()
    audit_module = '用户组管理'
