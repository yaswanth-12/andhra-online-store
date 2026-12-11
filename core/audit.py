"""Audit logging helpers (B1: all admin actions are written to an audit log)."""
import threading
from decimal import Decimal

from django.db.models import Model

_local = threading.local()


def set_current_request(request):
    _local.request = request


def get_current_request():
    return getattr(_local, "request", None)


def _jsonable(value):
    if isinstance(value, Model):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool, dict)):
        return value
    return str(value)


def model_snapshot(instance):
    data = {}
    for field in instance._meta.concrete_fields:
        data[field.name] = _jsonable(getattr(instance, field.attname))
    return data


def diff(before, after):
    changes = {}
    for key in set(before) | set(after):
        if before.get(key) != after.get(key):
            changes[key] = {"from": before.get(key), "to": after.get(key)}
    return changes


def log(action, obj=None, changes=None, user=None, actor=""):
    from .models import AuditLog

    request = get_current_request()
    if user is None and request is not None and getattr(request, "user", None) and request.user.is_authenticated:
        user = request.user
    ip = None
    if request is not None:
        ip = (request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR")) or None
    return AuditLog.objects.create(
        user=user,
        actor=actor,
        action=action,
        object_type=obj._meta.label if obj is not None else "",
        object_id=str(obj.pk) if obj is not None and obj.pk is not None else "",
        object_repr=str(obj)[:255] if obj is not None else "",
        changes={k: _jsonable(v) for k, v in (changes or {}).items()},
        ip_address=ip,
    )
