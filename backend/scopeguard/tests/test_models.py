from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from scopeguard.models import ChangeRequest, Project, ScopeItem


class ModelIntegrityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        owner = get_user_model().objects.create_user(username="demo-owner")
        cls.project = Project.objects.create(owner=owner, name="電商網站", hourly_rate=1500)
        cls.item = ScopeItem.objects.create(project=cls.project, title="訂單列表")
        cls.change = ChangeRequest.objects.create(
            project=cls.project,
            scope_item=cls.item,
            title="調整訂單列表",
            description="增加訂單狀態欄位",
            change_type="MODIFICATION",
            classification_reason="原始約定僅顯示訂單編號",
            estimated_minutes=180,
            scope_classification="OUT_OF_SCOPE",
            hourly_rate_snapshot=1500,
            additional_fee=4500,
        )

    def assert_update_rejected(self, row, **values):
        with self.assertRaises(IntegrityError), transaction.atomic():
            type(row).objects.filter(pk=row.pk).update(**values)
            # SQLite defers foreign-key checks until the outer transaction commits.
            connection.check_constraints()

    def test_new_evaluation_keeps_its_baseline_quote_and_pending_timestamp(self):
        change = ChangeRequest.objects.get(pk=self.change.pk)
        self.assertEqual(change.project, self.project)
        self.assertEqual(change.scope_item, self.item)
        self.assertEqual((change.hourly_rate_snapshot, change.additional_fee), (1500, 4500))
        self.assertEqual(change.status, "PENDING")
        self.assertIsNone(change.decided_at)
        self.assertTrue(timezone.is_aware(change.created_at))

    def test_foreign_keys_reject_missing_targets(self):
        for row, field in [
            (self.project, "owner_id"),
            (self.item, "project_id"),
            (self.change, "project_id"),
            (self.change, "scope_item_id"),
        ]:
            with self.subTest(row=row._meta.label, field=field):
                self.assert_update_rejected(row, **{field: 999_999})

    def test_an_evaluated_baseline_cannot_be_deleted(self):
        with self.assertRaises(ProtectedError):
            self.item.delete()
        self.assertTrue(ScopeItem.objects.filter(pk=self.item.pk).exists())

    def test_project_name_and_titles_must_be_present(self):
        for row, field in [
            (self.project, "name"),
            (self.item, "title"),
            (self.change, "title"),
        ]:
            for value in (None, ""):
                with self.subTest(row=row._meta.label, value=value):
                    self.assert_update_rejected(row, **{field: value})

    def test_project_rate_and_quote_snapshot_must_be_within_bounds(self):
        for row, field in [(self.project, "hourly_rate"), (self.change, "hourly_rate_snapshot")]:
            for rate in (-1, 0, 1_000_001):
                with self.subTest(field=field, rate=rate):
                    self.assert_update_rejected(row, **{field: rate})

    def test_minutes_and_fee_bounds(self):
        for field, value in [
            ("estimated_minutes", -1),
            ("estimated_minutes", 60_001),
            ("additional_fee", -1),
        ]:
            with self.subTest(field=field, value=value):
                self.assert_update_rejected(self.change, **{field: value})

    def test_zero_and_upper_bounds_can_be_stored(self):
        for rate in (1, 1_000_000):
            Project.objects.filter(pk=self.project.pk).update(hourly_rate=rate)
            self.project.refresh_from_db()
            self.assertEqual(self.project.hourly_rate, rate)

        changes = ChangeRequest.objects.filter(pk=self.change.pk)
        changes.update(
            change_type="CLARIFICATION",
            scope_classification="IN_SCOPE",
            hourly_rate_snapshot=1,
            estimated_minutes=0,
            additional_fee=0,
        )
        self.change.refresh_from_db()
        self.assertEqual((self.change.estimated_minutes, self.change.additional_fee), (0, 0))
        changes.update(
            change_type="ADDITION",
            scope_item=None,
            scope_classification="OUT_OF_SCOPE",
            hourly_rate_snapshot=1_000_000,
            estimated_minutes=60_000,
            additional_fee=1_000_000_000,
        )
        self.change.refresh_from_db()
        self.assertIsNone(self.change.scope_item)
        self.assertEqual(self.change.additional_fee, 1_000_000_000)

    def test_unknown_type_and_classification_are_rejected(self):
        for field in ("change_type", "scope_classification"):
            with self.subTest(field=field):
                self.assert_update_rejected(self.change, **{field: "UNKNOWN"})

    def test_status_and_decision_time_must_agree(self):
        now = timezone.now()
        for status, decided_at in [
            ("PENDING", now),
            ("ACCEPTED", None),
            ("REJECTED", None),
            ("UNKNOWN", now),
            ("UNKNOWN", None),
        ]:
            with self.subTest(status=status, decided_at=decided_at):
                self.assert_update_rejected(self.change, status=status, decided_at=decided_at)

    def test_both_terminal_statuses_allow_a_decision_timestamp(self):
        now = timezone.now()
        for status in ("ACCEPTED", "REJECTED"):
            with self.subTest(status=status), transaction.atomic():
                ChangeRequest.objects.filter(pk=self.change.pk).update(status=status, decided_at=now)
                self.change.refresh_from_db()
                self.assertEqual((self.change.status, self.change.decided_at), (status, now))
                transaction.set_rollback(True)
