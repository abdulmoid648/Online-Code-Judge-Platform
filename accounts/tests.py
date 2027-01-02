from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from accounts.admin import AccountUserAdmin
from accounts.models import AuditEvent

User = get_user_model()
TEST_CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "accounts-tests"}}


@override_settings(CACHES=TEST_CACHES, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AuthenticationTests(TestCase):
    def setUp(self):
        cache.clear()
        mail.get_connection()
        mail.outbox.clear()
        self.password = "Strong-Password-473!"
        self.student = User.objects.create_user(
            email="student@example.com",
            password=self.password,
            role=User.Role.STUDENT,
            email_verified=True,
        )

    def test_login_uses_email_and_records_success(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"email": "STUDENT@example.com", "password": self.password},
        )

        self.assertRedirects(response, reverse("accounts:dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.student.pk)
        self.assertTrue(AuditEvent.objects.filter(action="login_succeeded", actor=self.student).exists())

    def test_unverified_or_disabled_user_cannot_log_in(self):
        self.student.email_verified = False
        self.student.save(update_fields=["email_verified"])
        response = self.client.post(
            reverse("accounts:login"),
            {"email": self.student.email, "password": self.password},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

        self.student.email_verified = True
        self.student.is_active = False
        self.student.save(update_fields=["email_verified", "is_active"])
        response = self.client.post(
            reverse("accounts:login"),
            {"email": self.student.email, "password": self.password},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unverified_account_loses_existing_session(self):
        self.client.force_login(self.student)
        self.student.email_verified = False
        self.student.save(update_fields=["email_verified"])

        response = self.client.get(reverse("accounts:dashboard"))

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next=%2Faccounts%2Fdashboard%2F",
        )

    def test_repeated_failed_login_is_throttled(self):
        for _ in range(5):
            response = self.client.post(
                reverse("accounts:login"),
                {"email": "missing@example.com", "password": "wrong"},
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse("accounts:login"),
            {"email": "missing@example.com", "password": "wrong"},
        )
        self.assertEqual(response.status_code, 429)
        self.assertTrue(AuditEvent.objects.filter(action="login_failed").exists())

    def test_admin_login_is_also_throttled(self):
        admin = User.objects.create_superuser(email="admin@example.com", password=self.password)
        for _ in range(5):
            response = self.client.post(
                "/admin/login/",
                {"username": admin.email, "password": "wrong", "next": "/admin/"},
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            "/admin/login/",
            {"username": admin.email, "password": self.password, "next": "/admin/"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_successful_login_clears_failed_attempt_lockout(self):
        for _ in range(4):
            self.client.post(
                reverse("accounts:login"),
                {"email": self.student.email, "password": "wrong"},
            )
        self.client.post(
            reverse("accounts:login"),
            {"email": self.student.email, "password": self.password},
        )
        self.client.logout()
        response = self.client.post(
            reverse("accounts:login"),
            {"email": self.student.email, "password": self.password},
        )
        self.assertEqual(response.status_code, 302)

    def test_registration_sends_verification_and_blocks_login_until_verified(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("accounts:register"),
                {
                    "email": "New.Student@example.com",
                    "first_name": "New",
                    "last_name": "Student",
                    "password1": "Another-Strong-Password-839!",
                    "password2": "Another-Strong-Password-839!",
                },
            )
        self.assertEqual(response.status_code, 200)
        user = User.objects.get(email="new.student@example.com")
        self.assertFalse(user.email_verified)
        self.assertTrue(user.check_password("Another-Strong-Password-839!"))
        self.assertEqual(len(mail.outbox), 1)

        login_response = self.client.post(
            reverse("accounts:login"),
            {"email": user.email, "password": "Another-Strong-Password-839!"},
        )
        self.assertEqual(login_response.status_code, 200)

        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        verify_response = self.client.get(reverse("accounts:verify_email", kwargs={"uidb64": uid, "token": token}))
        self.assertEqual(verify_response.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.email_verified)
        self.assertTrue(AuditEvent.objects.filter(action="email_verified", target_id=str(user.pk)).exists())

    def test_password_reset_is_generic_and_updates_password(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("accounts:password_reset"), {"email": self.student.email})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        unknown_response = self.client.post(
            reverse("accounts:password_reset"), {"email": "not-registered@example.com"}
        )
        self.assertRedirects(unknown_response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        uid = urlsafe_base64_encode(force_bytes(self.student.pk))
        token = default_token_generator.make_token(self.student)
        reset_url = reverse("accounts:password_reset_confirm", kwargs={"uidb64": uid, "token": token})
        reset_start = self.client.get(reset_url)
        self.assertEqual(reset_start.status_code, 302)
        set_password_url = f"{reset_url.rsplit('/', 2)[0]}/set-password/"
        reset_response = self.client.post(
            set_password_url,
            {"new_password1": "Fresh-Strong-Password-123!", "new_password2": "Fresh-Strong-Password-123!"},
        )
        self.assertRedirects(reset_response, reverse("accounts:password_reset_complete"))
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("Fresh-Strong-Password-123!"))
        self.assertTrue(AuditEvent.objects.filter(action="password_reset", actor=self.student).exists())

    def test_role_routes_enforce_server_side_access(self):
        teacher = User.objects.create_user(
            email="teacher@example.com", password=self.password, role=User.Role.TEACHER, email_verified=True
        )
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("accounts:teacher_portal")).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:import_students")).status_code, 403)

        self.client.force_login(teacher)
        self.assertEqual(self.client.get(reverse("accounts:teacher_portal")).status_code, 200)
        self.assertEqual(self.client.get(reverse("accounts:student_portal")).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:admin_portal")).status_code, 403)

        staff_teacher = User.objects.create_user(
            email="staff-teacher@example.com",
            password=self.password,
            role=User.Role.TEACHER,
            is_staff=True,
            email_verified=True,
        )
        self.client.force_login(staff_teacher)
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_login_pages_are_separate_and_session_cookie_is_http_only(self):
        self.assertEqual(self.client.get(reverse("accounts:login")).status_code, 200)
        self.assertEqual(self.client.get("/admin/login/").status_code, 200)
        response = self.client.post(
            reverse("accounts:login"), {"email": self.student.email, "password": self.password}
        )
        self.assertTrue(response.cookies["sessionid"]["httponly"])
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")

    @override_settings(SESSION_COOKIE_SECURE=True)
    def test_session_cookie_can_be_marked_secure(self):
        response = self.client.post(
            reverse("accounts:login"), {"email": self.student.email, "password": self.password}
        )
        self.assertTrue(response.cookies["sessionid"]["secure"])

    def test_external_next_redirect_is_rejected(self):
        response = self.client.post(
            f"{reverse('accounts:login')}?next=https://attacker.example/",
            {"email": self.student.email, "password": self.password},
        )
        self.assertRedirects(response, reverse("accounts:dashboard"))

    def test_login_post_requires_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        response = csrf_client.post(
            reverse("accounts:login"), {"email": self.student.email, "password": self.password}
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_can_manage_accounts_and_audit_is_read_only(self):
        admin = User.objects.create_superuser(email="admin@example.com", password=self.password)
        self.client.force_login(admin)
        add_page = self.client.get("/admin/accounts/user/add/")
        self.assertEqual(add_page.status_code, 200)
        change_page = self.client.get(f"/admin/accounts/user/{self.student.pk}/change/")
        self.assertEqual(change_page.status_code, 200)
        self.assertContains(change_page, "Teacher / Judge")
        self.assertContains(change_page, "Student")
        self.assertNotContains(change_page, "Admin</option>")
        self.assertEqual(self.client.get("/admin/accounts/auditevent/").status_code, 200)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                "/admin/accounts/user/add/",
                {
                    "email": "new.teacher@example.com",
                    "role": User.Role.TEACHER,
                    "first_name": "New",
                    "last_name": "Teacher",
                },
            )
        self.assertEqual(response.status_code, 302)
        teacher = User.objects.get(email="new.teacher@example.com")
        self.assertEqual(teacher.role, User.Role.TEACHER)
        self.assertFalse(teacher.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(AuditEvent.objects.filter(action="account_created", target_id=str(teacher.pk)).exists())

    def test_admin_deactivate_and_delete_actions_are_audited(self):
        admin = User.objects.create_superuser(email="admin@example.com", password=self.password)
        teacher = User.objects.create_user(email="teacher@example.com", role=User.Role.TEACHER)
        request = RequestFactory().post("/admin/accounts/user/")
        request.user = admin
        user_admin = AccountUserAdmin(User, AdminSite())

        teacher.first_name = "Updated"
        user_admin.save_model(request, teacher, None, True)
        teacher.refresh_from_db()
        self.assertEqual(teacher.first_name, "Updated")
        self.assertTrue(AuditEvent.objects.filter(action="account_updated", target_id=str(teacher.pk)).exists())

        user_admin.deactivate_accounts(request, User.objects.filter(pk=teacher.pk))
        teacher.refresh_from_db()
        self.assertFalse(teacher.is_active)
        self.assertTrue(AuditEvent.objects.filter(action="account_deactivated", target_id=str(teacher.pk)).exists())

        teacher_id = teacher.pk
        user_admin.delete_model(request, teacher)
        self.assertFalse(User.objects.filter(pk=teacher.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(action="account_deleted", target_id=str(teacher_id)).exists())

    def test_admin_csv_import_creates_student_invitation(self):
        admin = User.objects.create_superuser(email="admin@example.com", password=self.password)
        self.client.force_login(admin)
        upload = SimpleUploadedFile(
            "students.csv",
            b"email,first_name,last_name\ninvite@example.com,Invited,Student\n",
            content_type="text/csv",
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("accounts:import_students"), {"file": upload})
        self.assertEqual(response.status_code, 200)
        invited = User.objects.get(email="invite@example.com")
        self.assertEqual(invited.role, User.Role.STUDENT)
        self.assertFalse(invited.email_verified)
        self.assertFalse(invited.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(AuditEvent.objects.filter(action="students_imported", actor=admin).exists())

        uid = urlsafe_base64_encode(force_bytes(invited.pk))
        token = default_token_generator.make_token(invited)
        activation = self.client.post(
            reverse("accounts:activate", kwargs={"uidb64": uid, "token": token}),
            {"new_password1": "Invite-Strong-Password-438!", "new_password2": "Invite-Strong-Password-438!"},
        )
        self.assertEqual(activation.status_code, 200)
        invited.refresh_from_db()
        self.assertTrue(invited.email_verified)
        self.assertTrue(invited.has_usable_password())

    def test_csv_duplicate_and_oversized_imports_are_rejected(self):
        admin = User.objects.create_superuser(email="admin@example.com", password=self.password)
        self.client.force_login(admin)
        duplicate = SimpleUploadedFile(
            "students.csv",
            b"email,first_name,last_name\nstudent@example.com,Existing,Student\n",
            content_type="text/csv",
        )
        self.assertEqual(
            self.client.post(reverse("accounts:import_students"), {"file": duplicate}).status_code,
            400,
        )
        oversized = SimpleUploadedFile("large.csv", b"x" * 1_000_001, content_type="text/csv")
        self.assertEqual(
            self.client.post(reverse("accounts:import_students"), {"file": oversized}).status_code,
            400,
        )

    def test_csv_invalid_email_is_rejected_without_creating_accounts(self):
        admin = User.objects.create_superuser(email="admin@example.com", password=self.password)
        self.client.force_login(admin)
        upload = SimpleUploadedFile(
            "students.csv",
            b"email,first_name,last_name\nnot-an-email,Invalid,Student\n",
            content_type="text/csv",
        )

        response = self.client.post(reverse("accounts:import_students"), {"file": upload})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(first_name="Invalid").exists())

