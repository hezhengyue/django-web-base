#!/usr/bin/env bash
# scripts/django.sh

# 生产路径专用：只执行已提交到 Git 的迁移文件，绝不在容器里生成迁移。
run_migrations() {
    log_info "执行 migrate（仅应用已有迁移文件）"
    MANAGE migrate --noinput
}

# 开发路径专用：先按应用生成迁移文件，再执行 migrate。
make_migrations() {

    log_info "检查 Django Models"

    if [[ -n "$PRIORITY_APP" ]]; then
        MANAGE makemigrations "$PRIORITY_APP" --noinput
    fi

    for app in $APPS_LIST; do

        [[ "$app" == "$PRIORITY_APP" ]] && continue

        MANAGE makemigrations "$app" --noinput
    done

    MANAGE makemigrations --noinput

    log_info "执行 migrate"

    MANAGE migrate --noinput
}

ensure_superuser() {

    log_info "检查超级用户"

    MANAGE shell -c "
import os
import sys

from django.contrib.auth import get_user_model

User = get_user_model()

username = os.environ.get('DJANGO_ADMIN_USER', 'admin')
email = os.environ.get('DJANGO_ADMIN_EMAIL', 'admin@example.com')
password = os.environ.get('DJANGO_ADMIN_PASSWORD', '')

user = User.objects.filter(username=username).first()
if user is not None:
    print('Superuser already exists')
    sys.exit(0)

# 用户不存在时必须提供明确密码；不提供固定兜底，避免公开弱口令被使用。
if not password or 'CHANGE_ME' in password.upper():
    print(
        'ERROR: 超级用户 ' + username + ' 不存在，且 DJANGO_ADMIN_PASSWORD '
        '未配置或仍为占位符。',
        file=sys.stderr,
    )
    print(
        '请在 .env 设置强密码后重试，或用 ./start.sh superuser 手动创建。',
        file=sys.stderr,
    )
    sys.exit(1)

user = User.objects.create(
    username=username,
    email=email,
    is_superuser=True,
    is_staff=True,
)
user.set_password(password)
user.save()
print('Superuser created')
"
}