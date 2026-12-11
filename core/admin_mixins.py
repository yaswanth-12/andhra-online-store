from core import audit


class AuditedAdmin:
    """Writes every back-office create, change, and delete to the audit log (B1, B4.5)."""

    def save_model(self, request, obj, form, change):
        before = {}
        if change and obj.pk:
            old = type(obj).objects.filter(pk=obj.pk).first()
            before = audit.model_snapshot(old) if old else {}
        super().save_model(request, obj, form, change)
        after = audit.model_snapshot(obj)
        action = f"{obj._meta.model_name}.{'change' if change else 'create'}"
        changes = audit.diff(before, after) if change else after
        if changes or not change:
            audit.log(action, obj, changes, user=request.user)

    def delete_model(self, request, obj):
        audit.log(f"{obj._meta.model_name}.delete", obj, audit.model_snapshot(obj), user=request.user)
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            audit.log(f"{obj._meta.model_name}.delete", obj, audit.model_snapshot(obj), user=request.user)
        super().delete_queryset(request, queryset)

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for obj in formset.deleted_objects:
            audit.log(f"{obj._meta.model_name}.delete", obj, audit.model_snapshot(obj), user=request.user)
            obj.delete()
        for obj in instances:
            before = {}
            if obj.pk:
                old = type(obj).objects.filter(pk=obj.pk).first()
                before = audit.model_snapshot(old) if old else {}
            obj.save()
            changes = audit.diff(before, audit.model_snapshot(obj)) if before else audit.model_snapshot(obj)
            if changes:
                audit.log(f"{obj._meta.model_name}.{'change' if before else 'create'}", obj, changes, user=request.user)
        formset.save_m2m()
