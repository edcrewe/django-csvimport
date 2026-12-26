# -*- coding: utf-8 -*-
import os

from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.test import Client
from django.test import override_settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile

from csvimport.tests.testcase import CommandTestCase
from csvimport.tests.models import Country, Item
from csvimport.models import CSVImport, get_models


class AdminTest(CommandTestCase):
    """Run test of csvimport admin UI"""

    def test_get_models(self):
        """Check that get_models is working to give a list of models for import"""
        models = get_models()
        self.assertTrue(len(models) > 6)
        self.assertIn(("csvimport.Item", "csvimport.Item"), models)

    def test_admin(self):
        c = Client()
        self.assertEqual(Item.objects.count(), 0)
        self.assertEqual(CSVImport.objects.count(), 0)
        self.user = User.objects.create_superuser(
            "admin", "admin@example.com", "letmein"
        )
        login = c.login(username="admin", password="letmein")
        fixpath = os.path.join(os.path.dirname(__file__), "fixtures", "test_plain.csv")
        with open(fixpath) as fp:
            fake_file = ContentFile(fp.read())
            fake_file.name = "test_plain.csv"
            data = {
                "model_name": "csvimport.Item",
                "field_list": "CODE_SHARE,CODE_ORG,ORGANISATION,DESCRIPTION,UOM,QUANTITY,STATUS",
                "upload_file": fake_file,
                "encoding": "utf-8",
            }
            response = c.post("/admin/csvimport/csvimport/add/", data, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(
            "csvimport.Item is not one of the available choices", str(response.content)
        )
        self.assertNotIn("This field is required", str(response.content))
        self.assertEqual(CSVImport.objects.count(), 1)
        self.assertEqual(Item.objects.count(), 9)
        return

    @override_settings(CSVIMPORT_MODELS=["csvimport.Country"])
    def test_admin_delegated_import_allowed_model(self):
        c = Client()
        self.assertEqual(Country.objects.count(), 0)
        self.assertEqual(CSVImport.objects.count(), 0)
        user = User.objects.create_user("importer", "importer@example.com", "letmein")
        user.is_staff = True
        user.save()
        csvimport_perm = Permission.objects.get(
            content_type=ContentType.objects.get_for_model(CSVImport),
            codename="add_csvimport",
        )
        country_add_perm = Permission.objects.get(
            content_type=ContentType.objects.get_for_model(Country),
            codename="add_country",
        )
        country_change_perm = Permission.objects.get(
            content_type=ContentType.objects.get_for_model(Country),
            codename="change_country",
        )
        user.user_permissions.add(csvimport_perm, country_add_perm, country_change_perm)
        login = c.login(username="importer", password="letmein")
        self.assertTrue(login)
        fixpath = os.path.join(os.path.dirname(__file__), "fixtures", "countries.csv")
        with open(fixpath) as fp:
            fake_file = ContentFile(fp.read())
            fake_file.name = "countries.csv"
            data = {
                "model_name": "csvimport.Country",
                "field_list": "",
                "upload_file": fake_file,
                "encoding": "utf-8",
            }
            response = c.post("/admin/csvimport/csvimport/add/", data, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(CSVImport.objects.count(), 1)
        self.assertTrue(Country.objects.count() > 0)
        return

    @override_settings(CSVIMPORT_MODELS=["auth.User"])
    def test_admin_delegated_import_auth_user_denied(self):
        c = Client()
        self.assertEqual(CSVImport.objects.count(), 0)
        user = User.objects.create_user("importer", "importer@example.com", "letmein")
        user.is_staff = True
        user.save()
        csvimport_perm = Permission.objects.get(
            content_type=ContentType.objects.get_for_model(CSVImport),
            codename="add_csvimport",
        )
        user_perm = Permission.objects.get(
            content_type=ContentType.objects.get_for_model(User),
            codename="add_user",
        )
        user.user_permissions.add(csvimport_perm, user_perm)
        login = c.login(username="importer", password="letmein")
        self.assertTrue(login)
        csv_data = (
            "username,password,is_staff,is_superuser,is_active,email\n"
            "pwned,not-hashed,1,1,1,pwned@example.invalid\n"
        ).encode()
        data = {
            "model_name": "auth.User",
            "field_list": "",
            "encoding": "utf-8",
            "upload_file": SimpleUploadedFile(
                "users.csv", csv_data, content_type="text/csv"
            ),
        }
        response = c.post("/admin/csvimport/csvimport/add/", data, follow=True)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(CSVImport.objects.count(), 0)
        return
