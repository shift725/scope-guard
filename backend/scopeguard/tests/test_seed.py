import os
import secrets
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from scopeguard.models import ChangeRequest, Project, ScopeItem
from scopeguard.services import decide_change, summarize_project


class SeedDemoTests(TestCase):
    project_name = "某電商網站開發專案"
    usernames = ("scopeguard-demo-a", "scopeguard-demo-b")

    def setUp(self):
        self.passwords = (secrets.token_urlsafe(24), secrets.token_urlsafe(24))

    def run_seed(self, passwords=None):
        if passwords is None:
            passwords = self.passwords
        variables = dict(zip(("SCOPEGUARD_DEMO_PASSWORD_A", "SCOPEGUARD_DEMO_PASSWORD_B"), passwords))
        with patch.dict(os.environ, variables):
            call_command("seed_demo", stdout=StringIO())

    def counts(self):
        return tuple(model.objects.count() for model in (get_user_model(), Project, ScopeItem, ChangeRequest))

    def test_initial_seed_and_rerun_have_stable_accounts_and_quotes(self):
        self.run_seed()
        self.run_seed(passwords=("", ""))
        self.assertEqual(self.counts(), (2, 1, 3, 3))
        users = list(get_user_model().objects.order_by("username"))
        self.assertEqual(tuple(user.username for user in users), self.usernames)
        for user, password in zip(users, self.passwords):
            self.assertTrue(user.is_active and not user.is_staff and not user.is_superuser)
            self.assertTrue(user.check_password(password))
        project = Project.objects.get(name=self.project_name, owner=users[0])
        self.assertEqual(project.hourly_rate, 1500)
        self.assertFalse(users[1].projects.exists())
        items = list(project.scope_items.order_by("pk"))
        self.assertEqual([item.title for item in items], ["Email 與密碼登入", "商品列表與搜尋", "訂單列表"])
        rows = list(project.change_requests.order_by("pk"))
        self.assertEqual([row.change_type for row in rows], ["CLARIFICATION", "ADDITION", "ADDITION"])
        self.assertEqual([row.scope_classification for row in rows], ["IN_SCOPE", "OUT_OF_SCOPE", "OUT_OF_SCOPE"])
        self.assertEqual([row.estimated_minutes for row in rows], [0, 240, 180])
        self.assertEqual([row.additional_fee for row in rows], [0, 6000, 4500])
        self.assertEqual([row.hourly_rate_snapshot for row in rows], [1500] * 3)
        self.assertEqual([row.scope_item_id for row in rows], [items[0].pk, None, None])
        self.assertEqual([row.status for row in rows], ["PENDING"] * 3)
        self.assertTrue(all(row.decided_at is None for row in rows))
        self.assertEqual(summarize_project(project), {"accepted_additional_fee": 0, "accepted_estimated_minutes": 0})

    def test_rerun_keeps_decisions_passwords_and_unrelated_data(self):
        self.run_seed()
        owner = get_user_model().objects.get(username=self.usernames[0])
        project = owner.projects.get()
        change = project.change_requests.get(estimated_minutes=180)
        self.assertTrue(decide_change(change, status="ACCEPTED"))
        decided_at = change.decided_at
        another_user = get_user_model().objects.create_user(username="other-owner")
        another_project = Project.objects.create(owner=another_user, name=self.project_name, hourly_rate=42)

        self.run_seed(passwords=(secrets.token_urlsafe(24), secrets.token_urlsafe(24)))
        self.assertEqual(self.counts(), (3, 2, 3, 3))
        change.refresh_from_db()
        self.assertEqual((change.status, change.decided_at, change.additional_fee), ("ACCEPTED", decided_at, 4500))
        self.assertEqual(summarize_project(project), {"accepted_additional_fee": 4500, "accepted_estimated_minutes": 180})
        for username, password in zip(self.usernames, self.passwords):
            self.assertTrue(get_user_model().objects.get(username=username).check_password(password))
        another_project.refresh_from_db()
        self.assertEqual((another_project.owner_id, another_project.hourly_rate), (another_user.pk, 42))

    def test_existing_unmarked_username_is_not_reused(self):
        user = get_user_model().objects.create_user(username=self.usernames[1], first_name="一般使用者")
        with self.assertRaises(CommandError):
            self.run_seed()
        user.refresh_from_db()
        self.assertEqual(user.first_name, "一般使用者")
        self.assertEqual(self.counts(), (1, 0, 0, 0))

    def test_incomplete_demo_is_reported_without_recreation(self):
        self.run_seed()
        get_user_model().objects.get(username=self.usernames[1]).delete()
        with self.assertRaises(CommandError):
            self.run_seed()
        self.assertEqual(self.counts(), (1, 1, 3, 3))

    def test_missing_demo_evaluation_is_reported_without_backfilling(self):
        self.run_seed()
        ChangeRequest.objects.get(estimated_minutes=240).delete()
        with self.assertRaisesMessage(CommandError, "示範基準或變更不完整"):
            self.run_seed(passwords=("", ""))
        self.assertEqual(self.counts(), (2, 1, 3, 2))

    def test_both_passwords_are_required_only_on_initial_seed(self):
        with self.assertRaisesMessage(CommandError, "SCOPEGUARD_DEMO_PASSWORD_B"):
            self.run_seed(passwords=(self.passwords[0], " "))
        self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_seed_rolls_back_if_evaluation_fails(self):
        with patch("scopeguard.management.commands.seed_demo.evaluate_change", side_effect=CommandError("無法建立評估")):
            with self.assertRaisesMessage(CommandError, "無法建立評估"):
                self.run_seed()
        self.assertEqual(self.counts(), (0, 0, 0, 0))
