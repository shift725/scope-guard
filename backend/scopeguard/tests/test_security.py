import json
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from rest_framework.test import APIClient, APITestCase

from scopeguard.models import ChangeRequest, Project, ScopeItem
from scopeguard.services import evaluate_change


class ApiSecurityTests(APITestCase):
    projects_url = "/api/v1/projects/"
    login_url = "/api-auth/login/"

    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.password = secrets.token_urlsafe(32)
        cls.owner = user_model.objects.create_user(username="account-a", password=cls.password)
        cls.other = user_model.objects.create_user(username="account-b")
        cls.project = Project.objects.create(owner=cls.owner, name="電商", hourly_rate=1500)
        cls.item = ScopeItem.objects.create(project=cls.project, title="訂單列表")
        cls.change = evaluate_change(project=cls.project, **cls.change_input())

    def setUp(self):
        self.project_url = f"{self.projects_url}{self.project.pk}/"
        self.changes_url = self.project_url + "change-requests/"
        self.change_url = f"/api/v1/change-requests/{self.change.pk}/"
        self.decision_url = self.change_url + "decision/"

    @staticmethod
    def project_input():
        return {"name": "另一專案", "hourly_rate": 500, "scope_items": [{"title": "搜尋"}]}

    @staticmethod
    def change_input():
        return {
            "title": "Excel 匯出",
            "description": "匯出訂單資料",
            "classification_reason": "原約定只有訂單列表",
            "change_type": "ADDITION",
            "estimated_minutes": 180,
        }

    def assert_api_error(self, response, status, code):
        self.assertEqual(response.status_code, status)
        body = response.json()
        self.assertEqual(set(body), {"code", "message", "fields"})
        self.assertEqual(body["code"], code)
        self.assertTrue(body["message"])
        self.assertIsInstance(body["fields"], dict)
        return body

    def test_all_nine_api_operations_require_a_session(self):
        operations = [
            ("get", self.projects_url, None),
            ("post", self.projects_url, self.project_input()),
            ("get", self.project_url, None),
            ("get", self.project_url + "scope-items/", None),
            ("get", self.changes_url, None),
            ("post", self.changes_url, self.change_input()),
            ("get", self.change_url, None),
            ("post", self.decision_url, {"status": "ACCEPTED"}),
            ("get", self.project_url + "summary/", None),
        ]
        for method, url, data in operations:
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url, data, format="json")
                body = self.assert_api_error(response, 403, "not_authenticated")
                self.assertEqual(body["fields"], {})
        self.assertEqual(Project.objects.count(), 1)
        self.assertEqual(ChangeRequest.objects.count(), 1)
        self.change.refresh_from_db()
        self.assertEqual(self.change.status, "PENDING")

    def test_other_account_resources_and_missing_resources_have_identical_404s(self):
        self.client.force_login(self.other)
        own = self.client.post(self.projects_url, self.project_input(), format="json")
        self.assertEqual(own.status_code, 201)
        self.assertEqual(Project.objects.get(pk=own.data["id"]).owner_id, self.other.pk)
        self.assertEqual([row["id"] for row in self.client.get(self.projects_url).json()], [own.data["id"]])
        missing_project = f"{self.projects_url}{self.project.pk + 1000}/"
        missing_change = f"/api/v1/change-requests/{self.change.pk + 1000}/"
        operations = [
            ("get", self.project_url, missing_project, None),
            ("get", self.project_url + "scope-items/", missing_project + "scope-items/", None),
            ("get", self.changes_url, missing_project + "change-requests/", None),
            ("post", self.changes_url, missing_project + "change-requests/", self.change_input()),
            ("get", self.change_url, missing_change, None),
            ("post", self.decision_url, missing_change + "decision/", {"status": "ACCEPTED"}),
            ("get", self.project_url + "summary/", missing_project + "summary/", None),
        ]
        for method, foreign_url, missing_url, data in operations:
            with self.subTest(method=method, url=foreign_url):
                send = getattr(self.client, method)
                blocked = self.assert_api_error(send(foreign_url, data, format="json"), 404, "not_found")
                missing = self.assert_api_error(send(missing_url, data, format="json"), 404, "not_found")
                self.assertEqual(blocked, missing)
        self.assertEqual(ChangeRequest.objects.count(), 1)
        self.change.refresh_from_db()
        self.assertEqual((self.change.status, self.change.decided_at, self.change.additional_fee), ("PENDING", None, 4500))

    def test_edit_and_delete_require_a_session_and_the_assessment_owner(self):
        missing_url = f"/api/v1/change-requests/{self.change.pk + 1000}/"
        for method, body in [("patch", {"estimated_minutes": 240}), ("delete", None)]:
            with self.subTest(method=method):
                self.client.logout()
                send = getattr(self.client, method)
                self.assert_api_error(send(self.change_url, body, format="json"), 403, "not_authenticated")
                self.client.force_login(self.other)
                blocked = self.assert_api_error(send(self.change_url, body, format="json"), 404, "not_found")
                missing = self.assert_api_error(send(missing_url, body, format="json"), 404, "not_found")
                self.assertEqual(blocked, missing)
        self.change.refresh_from_db()
        self.assertEqual((self.change.estimated_minutes, self.change.additional_fee), (180, 4500))

    def test_baseline_scope_errors_hide_whether_foreign_item_exists(self):
        self.client.force_login(self.other)
        target = Project.objects.create(owner=self.other, name="目標", hourly_rate=500)
        another = Project.objects.create(owner=self.other, name="另一專案", hourly_rate=500)
        same_account = ScopeItem.objects.create(project=another, title="搜尋")
        path = f"{self.projects_url}{target.pk}/change-requests/"
        bodies = []
        for item_id in [self.item.pk, same_account.pk, self.item.pk + 1000]:
            payload = self.change_input() | {"change_type": "MODIFICATION", "scope_item": item_id}
            error = self.assert_api_error(self.client.post(path, payload, format="json"), 400, "validation_error")
            self.assertEqual(set(error["fields"]), {"scope_item"})
            bodies.append(error)
        self.assertEqual(bodies, [bodies[0]] * 3)
        self.assertFalse(target.change_requests.exists())

    def test_protected_and_unknown_fields_are_rejected_before_writing(self):
        self.client.force_login(self.owner)
        project_fields = {"owner": self.other.pk, "updated_at": "", "unknown": True}
        blocked = self.client.post(self.projects_url, self.project_input() | project_fields, format="json")
        error = self.assert_api_error(blocked, 400, "validation_error")
        self.assertEqual(set(error["fields"]), set(project_fields))
        nested = self.project_input() | {"scope_items": [{"title": "合法"}, {"title": "另一項", "id": self.item.pk}]}
        error = self.assert_api_error(self.client.post(self.projects_url, nested, format="json"), 400, "validation_error")
        self.assertIn("id", error["fields"]["scope_items"]["1"])

        protected = {
            "project": self.project.pk,
            "status": "ACCEPTED",
            "scope_classification": "IN_SCOPE",
            "hourly_rate_snapshot": 1,
            "additional_fee": 1,
            "decided_at": None,
        }
        blocked = self.client.post(self.changes_url, self.change_input() | protected, format="json")
        error = self.assert_api_error(blocked, 400, "validation_error")
        self.assertEqual(set(error["fields"]), set(protected))
        decision = self.client.post(self.decision_url, {"status": "ACCEPTED", "additional_fee": 1}, format="json")
        self.assertEqual(set(self.assert_api_error(decision, 400, "validation_error")["fields"]), {"additional_fee"})
        self.assertEqual((Project.objects.count(), ScopeItem.objects.count(), ChangeRequest.objects.count()), (1, 1, 1))
        self.change.refresh_from_db()
        self.assertEqual((self.change.hourly_rate_snapshot, self.change.additional_fee, self.change.status), (1500, 4500, "PENDING"))

    def test_invalid_unicode_json_returns_a_regular_400(self):
        self.client.force_login(self.owner)
        invalid_text = chr(0xD800)
        for payload in [self.project_input() | {"description": invalid_text},
                        self.project_input() | {invalid_text: "unused"}]:
            with self.subTest(invalid_location="description" if invalid_text not in payload else "key"):
                response = self.client.post(
                    self.projects_url,
                    json.dumps(payload),
                    content_type="application/json",
                )
                error = self.assert_api_error(response, 400, "parse_error")
                self.assertEqual(error["fields"], {})
        self.assertEqual(Project.objects.count(), 1)

    def test_error_format_for_invalid_body_method_and_decision_conflict(self):
        self.client.force_login(self.owner)
        malformed = self.client.post(self.projects_url, '{"name":', content_type="application/json")
        self.assertEqual(self.assert_api_error(malformed, 400, "parse_error")["fields"], {})
        invalid = self.client.post(self.projects_url, [], format="json")
        self.assertIn("non_field_errors", self.assert_api_error(invalid, 400, "validation_error")["fields"])
        forbidden_method = self.client.put(self.change_url, {"status": "ACCEPTED"}, format="json")
        self.assertEqual(self.assert_api_error(forbidden_method, 405, "method_not_allowed")["fields"], {})
        self.assertIn("GET", forbidden_method.headers["Allow"])
        first = self.client.post(self.decision_url, {"status": "ACCEPTED"}, format="json")
        self.assertEqual(first.status_code, 200)
        repeat = self.client.post(self.decision_url, {"status": "REJECTED"}, format="json")
        self.assertEqual(self.assert_api_error(repeat, 409, "decision_conflict")["fields"], {})
        self.assertEqual(self.client.get(self.change_url).json(), first.json())

    def test_markup_and_quotes_round_trip_as_text_with_isolated_queries(self):
        self.client.force_login(self.owner)
        text = '<strong>假資料</strong> "姓氏" O\'Connor'
        payload = self.change_input() | {"description": text, "classification_reason": text}
        posted = self.client.post(self.changes_url, payload, format="json")
        self.assertEqual(posted.status_code, 201)
        change = ChangeRequest.objects.get(pk=posted.data["id"])
        read = self.client.get(f"/api/v1/change-requests/{change.pk}/", HTTP_ACCEPT="application/json")
        self.assertEqual(read.status_code, 200)
        self.assertEqual(read.headers["Content-Type"], "application/json")
        self.assertEqual((change.description, change.classification_reason), (text, text))
        self.assertEqual((read.json()["description"], read.json()["classification_reason"]), (text, text))
        self.assertEqual(self.change.project.change_requests.count(), 2)

    def test_login_and_all_write_operations_enforce_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        form = {"username": self.owner.username, "password": self.password, "next": self.projects_url}
        page = client.get(self.login_url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'name="csrfmiddlewaretoken"')
        csrf_name = settings.CSRF_COOKIE_NAME
        old_token = client.cookies[csrf_name].value
        self.assertEqual(client.post(self.login_url, form).status_code, 403)
        self.assertEqual(client.get(self.projects_url).status_code, 403)
        logged_in = client.post(self.login_url, form | {"csrfmiddlewaretoken": old_token})
        self.assertRedirects(logged_in, self.projects_url, fetch_redirect_response=False)
        new_token = client.cookies[csrf_name].value
        self.assertTrue(old_token != new_token, "Session login must rotate the CSRF token")

        removable = evaluate_change(project=self.project, **self.change_input())
        remove_url = f"/api/v1/change-requests/{removable.pk}/"
        writes = [
            ("post", self.projects_url, self.project_input(), 201),
            ("post", self.project_url + "scope-items/", {"title": "客服回覆", "description": "回覆時間"}, 201),
            ("post", self.changes_url, self.change_input(), 201),
            ("patch", self.change_url, {"estimated_minutes": 240}, 200),
            ("delete", remove_url, None, 204),
            ("post", self.decision_url, {"status": "ACCEPTED"}, 200),
        ]
        for method, url, payload, _ in writes:
            with self.subTest(method=method, url=url):
                send = getattr(client, method)
                rejected = send(url, payload, format="json")
                self.assert_api_error(rejected, 403, "permission_denied")
                stale = send(url, payload, format="json", HTTP_X_CSRFTOKEN=old_token)
                self.assert_api_error(stale, 403, "permission_denied")
        self.assertEqual((Project.objects.count(), ChangeRequest.objects.count()), (1, 2))
        self.assertEqual(self.project.scope_items.count(), 1)
        self.change.refresh_from_db()
        self.assertEqual(self.change.status, "PENDING")

        for method, url, payload, expected in writes:
            with self.subTest(method=method, url=url):
                response = getattr(client, method)(url, payload, format="json", HTTP_X_CSRFTOKEN=new_token)
                self.assertEqual(response.status_code, expected)
        self.assertEqual((Project.objects.count(), ChangeRequest.objects.count()), (2, 2))
        self.assertTrue(self.project.scope_items.filter(title="客服回覆", description="回覆時間").exists())
        self.assertFalse(ChangeRequest.objects.filter(pk=removable.pk).exists())
        self.change.refresh_from_db()
        self.assertEqual((self.change.status, self.change.additional_fee), ("ACCEPTED", 6000))

    def test_logout_requires_csrf_and_ends_only_the_current_session(self):
        logout_url = "/api/v1/session/logout/"
        current, separate = APIClient(enforce_csrf_checks=True), APIClient(enforce_csrf_checks=True)
        self.assert_api_error(current.post(logout_url), 403, "not_authenticated")
        form = {"username": self.owner.username, "password": self.password, "next": self.projects_url}

        def sign_in(client):
            self.assertEqual(client.get(self.login_url).status_code, 200)
            old_token = client.cookies[settings.CSRF_COOKIE_NAME].value
            response = client.post(self.login_url, form | {"csrfmiddlewaretoken": old_token})
            self.assertRedirects(response, self.projects_url, fetch_redirect_response=False)
            return old_token

        old_token = sign_in(current)
        sign_in(separate)
        session_key = current.cookies[settings.SESSION_COOKIE_NAME].value
        token = current.cookies[settings.CSRF_COOKIE_NAME].value
        self.assert_api_error(current.get(logout_url), 405, "method_not_allowed")
        self.assert_api_error(current.post(logout_url), 403, "permission_denied")
        self.assert_api_error(current.post(logout_url, HTTP_X_CSRFTOKEN=old_token), 403, "permission_denied")
        self.assertEqual(current.get(self.projects_url).status_code, 200)
        self.assertTrue(Session.objects.filter(session_key=session_key).exists())

        response = current.post(logout_url, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertFalse(Session.objects.filter(session_key=session_key).exists())
        self.assert_api_error(current.get(self.projects_url), 403, "not_authenticated")
        target = separate.get(self.projects_url)
        self.assertEqual(target.status_code, 200)
        self.assertEqual([project["id"] for project in target.data], [self.project.pk])
