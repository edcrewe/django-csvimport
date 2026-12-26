from datetime import datetime
from django import forms
from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.contrib.admin import ModelAdmin
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db import models

from csvimport.models import CSVImport


class CSVImportAdmin(ModelAdmin):
    """Custom model to not have much editable!"""

    readonly_fields = ["file_name", "upload_method", "error_log_html", "import_user"]
    fields = [
        "model_name",
        "field_list",
        "upload_file",
        "file_name",
        "encoding",
        "upload_method",
        "error_log_html",
        "import_user",
    ]
    formfield_overrides = {
        models.CharField: {"widget": forms.Textarea(attrs={"rows": "1", "cols": "40"})},
    }

    def save_model(self, request, obj, form, change):
        """Do save and process command - cant commit False
        since then file wont be found for reopening via right charset
        """
        model = self._resolve_model(obj.model_name)
        allowed_models = self._allowed_model_labels()
        if not request.user.is_superuser:
            self._check_allowed_model(request.user, model, allowed_models)
        form.save()
        from csvimport.management.commands.importcsv import Command

        cmd = Command()
        if obj.upload_file:
            obj.file_name = obj.upload_file.name
            defaults = self.filename_defaults(obj.file_name)
            cmd.setup(
                mappings=obj.field_list,
                modelname=obj.model_name,
                charset=obj.encoding,
                uploaded=obj.upload_file,
                defaults=defaults,
            )
        try:
            if not request.user.is_superuser:
                self._check_import_permissions(request.user, model, cmd, allowed_models)
        except PermissionDenied:
            self._cleanup_failed_import(obj)
            raise
        errors = cmd.run(logid=obj.id)
        if errors:
            obj.error_log = "\n".join(errors)
        obj.import_user = str(request.user)
        obj.import_date = datetime.now()
        obj.save()

    def _resolve_model(self, model_name):
        try:
            app_label, model_label = model_name.rsplit(".", 1)
        except ValueError as exc:
            raise PermissionDenied("Model name must be in app_label.ModelName format") from exc
        model = apps.get_model(app_label, model_label)
        if not model:
            raise PermissionDenied("Model %s could not be resolved" % model_name)
        return model

    def _allowed_model_labels(self):
        allowed = getattr(settings, "CSVIMPORT_MODELS", [])
        if not allowed:
            return set()
        normalized = set()
        for entry in allowed:
            if isinstance(entry, (list, tuple)):
                entry = entry[0]
            if hasattr(entry, "_meta"):
                normalized.add(entry._meta.label_lower)
            elif entry:
                normalized.add(str(entry).strip().lower())
        return normalized

    def _check_allowed_model(self, user, model, allowed_models):
        if not allowed_models:
            raise PermissionDenied(
                "CSVIMPORT_MODELS must be set for delegated imports"
            )
        model_label = model._meta.label_lower
        if model_label in {"auth.user", "auth.group", "auth.permission"}:
            raise PermissionDenied("Only superusers can import into auth models")
        if model_label not in allowed_models:
            raise PermissionDenied("Model is not permitted for CSV import")
        self._check_model_permissions(user, model, require_change=False)

    def _check_model_permissions(self, user, model, require_change):
        app_label = model._meta.app_label
        model_name = model._meta.model_name
        add_perm = "%s.add_%s" % (app_label, model_name)
        if not user.has_perm(add_perm):
            raise PermissionDenied("Missing add permission for %s" % model._meta.label)
        if require_change:
            change_perm = "%s.change_%s" % (app_label, model_name)
            if not user.has_perm(change_perm):
                raise PermissionDenied(
                    "Missing change permission for %s" % model._meta.label
                )

    def _check_import_permissions(self, user, model, cmd, allowed_models):
        mappings = self._prepare_mappings(cmd)
        pk_name = model._meta.pk.name
        requires_change = any(field == pk_name for _, field, _ in mappings)
        self._check_model_permissions(user, model, require_change=requires_change)
        for _, _, foreignkey in mappings:
            if not foreignkey:
                continue
            fk_model = self._resolve_foreignkey_model(cmd, foreignkey)
            if fk_model is None:
                raise PermissionDenied("Foreign key model could not be resolved")
            fk_label = fk_model._meta.label_lower
            if fk_label in {"auth.user", "auth.group", "auth.permission"}:
                raise PermissionDenied("Only superusers can import into auth models")
            if fk_label not in allowed_models:
                raise PermissionDenied("Related model is not permitted for CSV import")
            self._check_model_permissions(user, fk_model, require_change=False)

    def _prepare_mappings(self, cmd):
        if cmd.mappings:
            return cmd.mappings
        if not getattr(cmd, "csvfile", None):
            return []
        if not cmd.csvfile:
            return []
        mappingstr = cmd.parse_header(cmd.csvfile[0])
        if mappingstr:
            cmd.mappings = cmd.set_mappings(mappingstr)
        return cmd.mappings

    def _resolve_foreignkey_model(self, cmd, foreignkey):
        fk_key, _fk_field = foreignkey
        if not fk_key:
            return None
        if fk_key.find(".") > -1:
            app_label, fk_key = fk_key.split(".", 1)
        else:
            try:
                app_label = ContentType.objects.get(model=fk_key).app_label
            except ContentType.DoesNotExist:
                app_label = cmd.app_label
        return apps.get_model(app_label, fk_key)

    def _cleanup_failed_import(self, obj):
        if obj.upload_file:
            obj.upload_file.delete(save=False)
        obj.delete()

    def filename_defaults(self, filename):
        """Override this method to supply filename based data"""
        defaults = []
        splitters = {"/": -1, ".": 0, "_": 0}
        for splitter, index in splitters.items():
            if filename.find(splitter) > -1:
                filename = filename.split(splitter)[index]
        return defaults


admin.site.register(CSVImport, CSVImportAdmin)

# To see sample model in admin from test settings uncomment the following...
# from csvimport.tests.models import Item
# admin.site.register(Item)
