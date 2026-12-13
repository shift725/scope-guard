from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from scopeguard.models import DecisionStatus, Project, ScopeItem
from scopeguard.services import decide_change, evaluate_change


def baseline_url(project_id, item_id):
    return f"/api/v1/projects/{project_id}/scope-items/{item_id}/"


class BaselineMaintenanceTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user(username="baseline-owner")
        cls.other = get_user_model().objects.create_user(username="baseline-other")
        cls.project = Project.objects.create(owner=cls.owner, name="電商網站", hourly_rate=1500)
        cls.item = cls.project.scope_items.create(title="訂單列表", description="依日期排列")
        cls.spare = cls.project.scope_items.create(title="會員登入")

    def setUp(self):
        self.client.force_login(self.owner)
        self.url = baseline_url(self.project.pk, self.item.pk)
        self.project_url = f"/api/v1/projects/{self.project.pk}/"
        self.collection_url = self.project_url + "scope-items/"

    def test_append_keeps_existing_baseline_assessment_and_summary(self):
        change = evaluate_change(
            project=self.project, scope_item=self.item.pk, change_type="MODIFICATION",
            estimated_minutes=120, title="訂單排序", description="補充排序", classification_reason="超出約定",
        )
        self.assertTrue(decide_change(change, status=DecisionStatus.ACCEPTED))
        original_items = self.client.get(self.collection_url).data
        changes_url = self.project_url + "change-requests/"
        summary_url = self.project_url + "summary/"
        original_changes = self.client.get(changes_url).data
        original_summary = self.client.get(summary_url).data
        created = self.client.post(self.collection_url, {"title": "客服回覆"}, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertEqual((created.data["title"], created.data["description"]), ("客服回覆", ""))
        self.assertTrue(created.data["created_at"])
        self.assertEqual(self.client.get(self.collection_url).data, original_items + [created.data])
        self.assertEqual(self.client.get(self.project_url).data["scope_items"], original_items + [created.data])
        self.assertEqual(self.client.get(changes_url).data, original_changes)
        self.assertEqual(self.client.get(summary_url).data, original_summary)

    def test_invalid_appends_leave_the_baseline_unchanged(self):
        for body in ({}, {"title": " "}, {"title": "a" * 201}, {"title": "標題", "description": "a" * 4001},
                     {"title": "標題", "project": self.project.pk}, {"title": "標題", "id": self.item.pk}):
            with self.subTest(body=list(body)):
                self.assertEqual(self.client.post(self.collection_url, body, format="json").status_code, 400)
        self.assertEqual(self.project.scope_items.count(), 2)

    def test_partial_update_keeps_identity_and_omitted_description(self):
        response = self.client.patch(self.url, {"title": "訂單清單"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.item.pk)
        self.item.refresh_from_db()
        self.assertEqual((self.item.title, self.item.description), ("訂單清單", "依日期排列"))
        detail = self.client.get(f"/api/v1/projects/{self.project.pk}/").data
        self.assertEqual(detail["scope_items"][0], response.data)

    def test_invalid_input_keeps_original_item(self):
        for body in ({}, {"title": "  "}, {"title": 42}, {"description": "a" * 4001},
                     {"project": self.project.pk}, {"id": self.spare.pk}):
            with self.subTest(body=list(body)):
                self.assertEqual(self.client.patch(self.url, body, format="json").status_code, 400)
        self.item.refresh_from_db()
        self.assertEqual((self.item.title, self.item.description), ("訂單列表", "依日期排列"))

    def test_delete_requires_another_baseline_but_last_item_remains_editable(self):
        self.assertEqual(self.client.delete(self.url).status_code, 204)
        self.assertFalse(ScopeItem.objects.filter(pk=self.item.pk).exists())
        self.assertEqual(self.client.delete(self.url).status_code, 404)
        spare_url = baseline_url(self.project.pk, self.spare.pk)
        self.assertEqual(self.client.patch(spare_url, {"description": "電子郵件"}, format="json").status_code, 200)
        response = self.client.delete(spare_url)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "last_scope_item")
        self.assertEqual(list(self.project.scope_items.values_list("pk", flat=True)), [self.spare.pk])

    def test_any_evaluation_status_protects_a_referenced_item(self):
        change = evaluate_change(
            project=self.project, scope_item=self.item.pk, change_type="CLARIFICATION",
            estimated_minutes=0, title="欄位提示", description="釐清提示文字", classification_reason="沿用約定",
        )
        for decision_status in DecisionStatus.values:
            with self.subTest(status=decision_status):
                change.status = decision_status
                change.decided_at = None if decision_status == DecisionStatus.PENDING else timezone.now()
                change.save(update_fields=["status", "decided_at"])
                responses = [
                    self.client.patch(self.url, {"title": "新約定"}, format="json"),
                    self.client.delete(self.url),
                ]
                self.assertEqual([response.status_code for response in responses], [409, 409])
                self.assertEqual([response.data["code"] for response in responses], ["scope_item_referenced"] * 2)
        change.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(change.scope_item_id, self.item.pk)
        self.assertEqual(self.item.title, "訂單列表")

    def test_wrong_project_and_other_owner_get_not_found(self):
        other_project = Project.objects.create(owner=self.owner, name="另一專案", hourly_rate=1500)
        wrong_project_url = baseline_url(other_project.pk, self.item.pk)
        for method in ["patch", "delete"]:
            with self.subTest(method=method):
                self.client.force_login(self.owner)
                action = getattr(self.client, method)
                self.assertEqual(action(wrong_project_url, {"title": "修改"}, format="json").status_code, 404)
                self.client.force_login(self.other)
                response = action(self.url, {"title": "修改"}, format="json")
                missing = action(baseline_url(self.project.pk, self.item.pk + 1000), {"title": "修改"}, format="json")
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.data, missing.data)
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, "訂單列表")

    def test_append_cannot_disclose_or_write_another_accounts_project(self):
        self.client.force_login(self.other)
        missing = f"/api/v1/projects/{self.project.pk + 1000}/scope-items/"
        for body in ({"title": "客服回覆"}, {}):
            with self.subTest(body=body):
                denied = self.client.post(self.collection_url, body, format="json")
                absent = self.client.post(missing, body, format="json")
                self.assertEqual((denied.status_code, absent.status_code), (404, 404))
                self.assertEqual(denied.data, absent.data)
        self.assertEqual(self.project.scope_items.count(), 2)

    def test_session_writes_require_login_and_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        for user in [None, self.owner]:
            with self.subTest(signed_in=user is not None):
                if user is not None:
                    client.force_login(user)
                self.assertEqual(client.post(self.collection_url, {"title": "新增"}, format="json").status_code, 403)
                self.assertEqual(client.patch(self.url, {"title": "修改"}, format="json").status_code, 403)
                self.assertEqual(client.delete(self.url).status_code, 403)
        self.assertEqual(self.project.scope_items.count(), 2)


class ConcurrentBaselineMaintenanceTests(TransactionTestCase):
    def setUp(self):
        self.assertFalse(connection.creation.is_in_memory_db(connection.settings_dict["NAME"]))
        owner = get_user_model().objects.create_user(username="concurrent-baseline-owner")
        self.project = Project.objects.create(owner=owner, name="並行修改", hourly_rate=1500)
        self.item = self.project.scope_items.create(title="訂單列表")
        self.spare = self.project.scope_items.create(title="會員登入")
        self.first_client, self.second_client = APIClient(), APIClient()
        self.first_client.force_login(owner)
        self.second_client.force_login(owner)

    def run_concurrently(self, first_action, second_action, *, first_writer=None):
        ready = Barrier(2)
        writer_locked = Event()
        contender_ready = Event()

        def run(action, index):
            def coordinate_write(execute, sql, params, many, context):
                if sql != "BEGIN IMMEDIATE" or first_writer is None:
                    return execute(sql, params, many, context)
                if index == first_writer:
                    result = execute(sql, params, many, context)
                    writer_locked.set()
                    self.assertTrue(contender_ready.wait(timeout=5))
                    return result
                self.assertTrue(writer_locked.wait(timeout=5))
                contender_ready.set()
                return execute(sql, params, many, context)

            try:
                connection.ensure_connection()
                db_connection = connection.connection
                ready.wait(timeout=5)
                with connection.execute_wrapper(coordinate_write):
                    return db_connection, action()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(run, first_action, 0)
            second = workers.submit(run, second_action, 1)
            first_connection, first_response = first.result(timeout=15)
            second_connection, second_response = second.result(timeout=15)

        self.assertIsNot(first_connection, second_connection)
        return first_response, second_response

    def test_concurrent_deletions_leave_one_item(self):
        first, second = self.run_concurrently(
            lambda: self.first_client.delete(baseline_url(self.project.pk, self.item.pk)),
            lambda: self.second_client.delete(baseline_url(self.project.pk, self.spare.pk)),
        )
        self.assertEqual(sorted([first.status_code, second.status_code]), [204, 409])
        self.assertEqual(self.project.scope_items.count(), 1)

    def test_concurrent_delete_and_assessment_preserve_the_reference_in_both_orders(self):
        for first_writer, expected in [(0, (204, 400)), (1, (409, 201))]:
            with self.subTest(first_writer=first_writer):
                item = self.project.scope_items.create(title="商品搜尋")
                deleted, created = self.run_concurrently(
                    lambda: self.first_client.delete(baseline_url(self.project.pk, item.pk)),
                    lambda: self.second_client.post(
                        f"/api/v1/projects/{self.project.pk}/change-requests/",
                        {"title": "欄位提示", "description": "調整提示文字", "classification_reason": "沿用約定",
                         "change_type": "CLARIFICATION", "estimated_minutes": 0, "scope_item": item.pk},
                        format="json",
                    ),
                    first_writer=first_writer,
                )
                self.assertEqual((deleted.status_code, created.status_code), expected)
                self.assertEqual(
                    self.project.change_requests.filter(scope_item_id=item.pk).exists(), created.status_code == 201,
                )
                self.assertEqual(self.project.scope_items.filter(pk=item.pk).exists(), created.status_code == 201)
