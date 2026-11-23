"""审计数据脱敏与对象信息提取。

所有进入 changes / extra 的数据都要经过这里，避免密码、Token、Cookie 落库。
"""
import json

SENSITIVE_KEYWORDS = (
    'password', 'passwd', 'pwd', 'token', 'secret', 'cookie',
    'session', 'csrf', 'authorization', 'api_key', 'apikey', 'access_key',
)


def is_sensitive_key(key):
    lowered = str(key).lower()
    return any(word in lowered for word in SENSITIVE_KEYWORDS)


def sanitize_value(value):
    """递归脱敏；不可序列化对象退化为字符串，保证 JSONField 永不写失败。"""
    if isinstance(value, dict):
        return {
            str(k): ('***' if is_sensitive_key(k) else sanitize_value(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [sanitize_value(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def sanitize_changes(changes, exclude_fields=()):
    """过滤敏感键与排除字段后返回可安全入库的字典。"""
    if not isinstance(changes, dict):
        return {}
    excluded = set(exclude_fields or ())
    return {
        str(key): sanitize_value(value)
        for key, value in changes.items()
        if not is_sensitive_key(key) and key not in excluded
    }


def serialize_value(value):
    """把任意字段值转成 JSONField 可存的字符串。"""
    if value is None:
        return ''
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def object_info(instance):
    """从模型实例提取 object_type / object_id / object_repr，不建立外键。"""
    if instance is None:
        return '', '', ''
    meta = getattr(instance, '_meta', None)
    object_type = getattr(meta, 'label', type(instance).__name__) if meta else type(instance).__name__
    object_id = str(getattr(instance, 'pk', '') or '')
    try:
        object_repr = str(instance)[:255]
    except Exception:
        object_repr = object_type
    return object_type, object_id, object_repr


def model_to_changes(old_obj, new_obj, changed_fields, exclude_fields=()):
    """把 form.changed_data 转成 {field: {old, new}} 结构。"""
    changes = {}
    excluded = set(exclude_fields or ())
    for name in changed_fields or ():
        field_name = str(name)
        if field_name in excluded or is_sensitive_key(field_name):
            continue
        if not hasattr(new_obj, field_name):
            continue
        old_value = serialize_value(getattr(old_obj, field_name, None)) if old_obj is not None else None
        new_value = serialize_value(getattr(new_obj, field_name, None))
        changes[field_name] = {'old': old_value, 'new': new_value}
    return changes
