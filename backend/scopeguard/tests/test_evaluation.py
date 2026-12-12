from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from scopeguard.models import ChangeRequest, Project, ScopeItem


class EvaluationTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user(username="evaluator")
        cls.project = Project.objects.create(owner=cls.owner, name="電商", hourly_rate=1500)
        cls.item = ScopeItem.objects.create(project=cls.project, title="訂單列表")

    def setUp(self):
        self.client.force_login(self.owner)
        self.url = f"/api/v1/projects/{self.project.pk}/change-requests/"

    def submit(self, **fields):
        payload = {
            "title": "匯出訂單",
            "description": "提供 Excel 匯出",
            "classification_reason": "基準僅約定列表",
            "change_type": "ADDITION",
            "estimated_minutes": 180,
        }
        return self.client.post(self.url, payload | fields, format="json")

    def test_three_types_and_persisted_results(self):
        for kind, item_id, minutes, classification, fee in [
            ("CLARIFICATION", self.item.pk, 0, "IN_SCOPE", 0),
            ("MODIFICATION", self.item.pk, 60, "OUT_OF_SCOPE", 1500),
            ("ADDITION", None, 180, "OUT_OF_SCOPE", 4500),
        ]:
            with self.subTest(kind=kind):
                response = self.submit(change_type=kind, scope_item=item_id, estimated_minutes=minutes)
                self.assertEqual(response.status_code, 201)
                data = response.json()
                row = ChangeRequest.objects.get(pk=data["id"])
                self.assertEqual((row.project_id, row.scope_item_id), (self.project.pk, item_id))
                self.assertEqual((row.change_type, row.estimated_minutes), (kind, minutes))
                self.assertEqual((row.scope_classification, row.hourly_rate_snapshot, row.additional_fee),
                                 (classification, 1500, fee))
                self.assertEqual((data["status"], data["decided_at"]), ("PENDING", None))
                self.assertIsNotNone(data["created_at"])
                self.assertEqual(data["classification_reason"], "基準僅約定列表")
                self.assertEqual(self.client.get(f"/api/v1/change-requests/{row.pk}/").json(), data)
        listed = self.client.get(self.url)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([r["additional_fee"] for r in listed.json()], [0, 1500, 4500])

    def test_invalid_type_link_and_minutes_leave_no_row(self):
        for fields in [
            {"change_type": "UNKNOWN"}, {"change_type": "MODIFICATION"},
            {"change_type": "CLARIFICATION", "estimated_minutes": 0},
            {"change_type": "CLARIFICATION", "scope_item": self.item.pk, "estimated_minutes": 1},
            {"change_type": "MODIFICATION", "scope_item": self.item.pk, "estimated_minutes": 0},
            {"scope_item": self.item.pk}, {"estimated_minutes": 0}, {"estimated_minutes": -1},
            {"estimated_minutes": 60001}, {"estimated_minutes": 1.5}, {"estimated_minutes": True},
            {"estimated_minutes": "60"}, {"classification_reason": " "}, {"description": ""},
            {"title": ""}, {"title": "x" * 201}, {"scope_item": True},
        ]:
            with self.subTest(fields=fields):
                self.assertEqual(self.submit(**fields).status_code, 400)
                self.assertFalse(ChangeRequest.objects.exists())

    def test_cross_project_or_nonexistent_item_returns_same_field_error(self):
        other_user = get_user_model().objects.create_user(username="other-owner")
        errors = []
        for owner in (self.owner, other_user):
            project = Project.objects.create(owner=owner, name="不同專案", hourly_rate=1500)
            item = ScopeItem.objects.create(project=project, title="另一項基準")
            response = self.submit(change_type="MODIFICATION", scope_item=item.pk)
            self.assertEqual(response.status_code, 400)
            errors.append(response.json())
        missing = self.submit(change_type="MODIFICATION", scope_item=999999)
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(errors, [missing.json(), missing.json()])
        self.assertFalse(ChangeRequest.objects.exists())

    def test_rounding_and_snapshot_after_rate_changes(self):
        expected_fees = []
        for rate, minutes, fee in [(1, 1, 0), (29, 1, 0), (30, 1, 1), (1_000_000, 60_000, 1_000_000_000)]:
            Project.objects.filter(pk=self.project.pk).update(hourly_rate=rate)
            response = self.submit(estimated_minutes=minutes)
            self.assertEqual(response.status_code, 201)
            self.assertEqual((response.data["hourly_rate_snapshot"], response.data["additional_fee"]), (rate, fee))
            expected_fees.append((rate, fee))
        stored = self.project.change_requests.order_by("pk").values_list("hourly_rate_snapshot", "additional_fee")
        self.assertEqual(list(stored), expected_fees)

    def test_derived_fields_are_not_accepted(self):
        for field in ["status", "project", "owner", "id", "hourly_rate_snapshot", "additional_fee",
                      "scope_classification", "created_at", "decided_at"]:
            with self.subTest(field=field):
                self.assertEqual(self.submit(**{field: 1}).status_code, 400)
                self.assertFalse(ChangeRequest.objects.exists())

    def test_other_user_cannot_create_list_or_read_an_evaluation(self):
        created = self.submit()
        self.assertEqual(created.status_code, 201)
        detail = f"/api/v1/change-requests/{created.data['id']}/"
        other = get_user_model().objects.create_user(username="other")
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.submit().status_code, 404)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(ChangeRequest.objects.count(), 1)

    def test_assessment_cannot_be_edited_or_deleted(self):
        created = self.submit()
        self.assertEqual(created.status_code, 201)
        detail = f"/api/v1/change-requests/{created.data['id']}/"
        self.assertEqual(self.client.patch(detail, {"additional_fee": 1}, format="json").status_code, 405)
        self.assertEqual(self.client.delete(detail).status_code, 405)
        self.assertEqual(self.client.get(detail).json(), created.json())
