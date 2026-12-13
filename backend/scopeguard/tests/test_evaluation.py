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

    def test_pending_assessment_can_be_edited_using_its_original_rate(self):
        created = self.submit().json()
        detail = f"/api/v1/change-requests/{created['id']}/"
        Project.objects.filter(pk=self.project.pk).update(hourly_rate=2000)
        response = self.client.patch(detail, {"estimated_minutes": 240}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), created | {"estimated_minutes": 240, "additional_fee": 6000})
        self.assertEqual(self.client.get(detail).json(), response.json())
        self.assertEqual(
            self.client.get(f"/api/v1/projects/{self.project.pk}/summary/").json(),
            {"accepted_additional_fee": 0, "accepted_estimated_minutes": 0},
        )

    def test_change_types_validate_the_combined_fields_and_recalculate(self):
        created = self.submit().json()
        detail = f"/api/v1/change-requests/{created['id']}/"
        for fields, classification, fee in [
            ({"change_type": "MODIFICATION", "scope_item": self.item.pk}, "OUT_OF_SCOPE", 4500),
            ({"change_type": "CLARIFICATION", "estimated_minutes": 0}, "IN_SCOPE", 0),
            ({"change_type": "ADDITION", "scope_item": None, "estimated_minutes": 60}, "OUT_OF_SCOPE", 1500),
        ]:
            with self.subTest(kind=fields["change_type"]):
                response = self.client.patch(detail, fields, format="json")
                self.assertEqual(response.status_code, 200)
                created = created | fields | {"scope_classification": classification, "additional_fee": fee}
                self.assertEqual(response.json(), created)
        self.assertEqual(self.client.get(detail).json(), created)

    def test_invalid_patch_leaves_the_assessment_unchanged(self):
        created = self.submit().json()
        detail = f"/api/v1/change-requests/{created['id']}/"
        other_project = Project.objects.create(owner=self.owner, name="其他專案", hourly_rate=1500)
        other_item = other_project.scope_items.create(title="其他專案基準")
        for change in [
            {}, {"title": " "}, {"scope_item": self.item.pk}, {"change_type": "CLARIFICATION"},
            {"change_type": "MODIFICATION", "scope_item": other_item.pk}, {"estimated_minutes": 0},
            {"additional_fee": 1}, {"hourly_rate_snapshot": 1}, {"status": "ACCEPTED"},
        ]:
            with self.subTest(change=change):
                self.assertEqual(self.client.patch(detail, change, format="json").status_code, 400)
        self.assertEqual(self.client.get(detail).json(), created)

    def test_delete_pending_assessments_releases_only_their_own_baseline_references(self):
        fields = {"change_type": "MODIFICATION", "scope_item": self.item.pk}
        first = self.submit(**fields).json()
        second = self.submit(**fields).json()
        detail = f"/api/v1/change-requests/{first['id']}/"
        other_detail = f"/api/v1/change-requests/{second['id']}/"
        baseline = f"/api/v1/projects/{self.project.pk}/scope-items/{self.item.pk}/"
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.assertEqual(self.client.get(self.url).json(), [second])
        self.assertEqual(self.client.patch(baseline, {"title": "重命名"}, format="json").status_code, 409)

        self.assertEqual(self.client.delete(other_detail).status_code, 204)
        self.assertEqual(self.client.get(self.url).json(), [])
        self.assertEqual(self.client.patch(baseline, {"title": "重命名"}, format="json").status_code, 200)
        conflict = self.client.delete(baseline)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["code"], "last_scope_item")

    def test_editing_or_deleting_terminal_assessments_returns_a_conflict(self):
        for status in ("ACCEPTED", "REJECTED"):
            with self.subTest(status=status):
                created = self.submit().json()
                detail = f"/api/v1/change-requests/{created['id']}/"
                decided = self.client.post(detail + "decision/", {"status": status}, format="json")
                self.assertEqual(decided.status_code, 200)
                response = self.client.patch(detail, {"estimated_minutes": 240}, format="json")
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.json()["code"], "decision_conflict")
                deleted = self.client.delete(detail)
                self.assertEqual(deleted.status_code, 409)
                self.assertEqual(deleted.json()["code"], "decision_conflict")
                self.assertEqual(self.client.get(detail).json(), decided.json())
