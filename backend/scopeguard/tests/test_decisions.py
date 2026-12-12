from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils.dateparse import parse_datetime
from rest_framework.test import APIClient, APITestCase

from scopeguard.models import ChangeRequest, Project, ScopeItem
from scopeguard.services import evaluate_change


def create_evaluation(project, *, minutes=180, scope_item=None):
    return evaluate_change(
        project=project,
        title="變更需求",
        description="變更內容",
        change_type="CLARIFICATION" if scope_item else "ADDITION",
        classification_reason="依原始需求判定",
        estimated_minutes=minutes,
        scope_item=scope_item,
    )


def decision_url(change):
    return f"/api/v1/change-requests/{change.pk}/decision/"


class DecisionApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user(username="reviewer")
        cls.project = Project.objects.create(owner=cls.owner, name="電商", hourly_rate=1500)

    def setUp(self):
        self.client.force_login(self.owner)

    def decide(self, change, status):
        return self.client.post(decision_url(change), {"status": status}, format="json")

    def summary(self, project):
        response = self.client.get(f"/api/v1/projects/{project.pk}/summary/")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_accept_and_reject_record_a_single_decision(self):
        for status, opposite in [("ACCEPTED", "REJECTED"), ("REJECTED", "ACCEPTED")]:
            with self.subTest(status=status):
                change = create_evaluation(self.project)
                response = self.decide(change, status)
                self.assertEqual(response.status_code, 200)
                change.refresh_from_db()
                self.assertEqual(change.status, status)
                self.assertIsNotNone(change.decided_at)
                self.assertEqual(parse_datetime(response.data["decided_at"]), change.decided_at)
                self.assertEqual((response.data["additional_fee"], change.additional_fee), (4500, 4500))
                decided_at = change.decided_at

                self.assertEqual(self.decide(change, status).status_code, 409)
                self.assertEqual(self.decide(change, opposite).status_code, 409)
                change.refresh_from_db()
                self.assertEqual((change.status, change.decided_at), (status, decided_at))

    def test_only_accepted_or_rejected_status_is_writable(self):
        change = create_evaluation(self.project)
        for payload in [{}, {"status": "PENDING"}, {"status": "UNKNOWN"}, {"status": None},
                        {"status": "ACCEPTED", "additional_fee": 1}]:
            with self.subTest(payload=payload):
                response = self.client.post(decision_url(change), payload, format="json")
                self.assertEqual(response.status_code, 400)
        change.refresh_from_db()
        self.assertEqual((change.status, change.decided_at, change.additional_fee), ("PENDING", None, 4500))

    def test_empty_summary_and_exclusion_of_other_statuses_and_projects(self):
        empty = {"accepted_additional_fee": 0, "accepted_estimated_minutes": 0}
        self.assertEqual(self.summary(self.project), empty)
        create_evaluation(self.project, minutes=120)
        self.assertEqual(self.summary(self.project), empty)
        self.assertEqual(self.decide(create_evaluation(self.project, minutes=60), "REJECTED").status_code, 200)

        baseline = ScopeItem.objects.create(project=self.project, title="訂單列表")
        clarification = create_evaluation(self.project, minutes=0, scope_item=baseline.pk)
        self.assertEqual(self.decide(clarification, "ACCEPTED").status_code, 200)
        # A historical in-scope row with nonzero values must still be excluded by classification.
        ChangeRequest.objects.filter(pk=clarification.pk).update(estimated_minutes=7, additional_fee=175)

        other_project = Project.objects.create(owner=self.owner, name="另一專案", hourly_rate=2000)
        self.assertEqual(self.decide(create_evaluation(other_project), "ACCEPTED").status_code, 200)
        accepted = create_evaluation(self.project)
        self.assertEqual(self.decide(accepted, "ACCEPTED").status_code, 200)
        self.assertEqual(self.summary(self.project), {"accepted_additional_fee": 4500, "accepted_estimated_minutes": 180})

    def test_summary_sums_stored_rounded_fees_and_zero_fee_minutes(self):
        for rate, count, fee in [(29, 1, 0), (30, 2, 2)]:
            with self.subTest(rate=rate):
                project = Project.objects.create(owner=self.owner, name=f"費率 {rate}", hourly_rate=rate)
                for _ in range(count):
                    self.assertEqual(self.decide(create_evaluation(project, minutes=1), "ACCEPTED").status_code, 200)
                Project.objects.filter(pk=project.pk).update(hourly_rate=1500)
                self.assertEqual(
                    self.summary(project),
                    {"accepted_additional_fee": fee, "accepted_estimated_minutes": count},
                )

    def test_decision_and_summary_require_the_project_owner(self):
        change = create_evaluation(self.project)
        summary = f"/api/v1/projects/{self.project.pk}/summary/"
        self.client.logout()
        self.assertEqual(self.decide(change, "ACCEPTED").status_code, 403)
        self.assertEqual(self.client.get(summary).status_code, 403)
        other = get_user_model().objects.create_user(username="other-reviewer")
        self.client.force_login(other)
        self.assertEqual(self.decide(change, "ACCEPTED").status_code, 404)
        self.assertEqual(self.client.get(summary).status_code, 404)
        change.refresh_from_db()
        self.assertEqual((change.status, change.decided_at), ("PENDING", None))


class ConcurrentDecisionTests(TransactionTestCase):
    def test_opposite_decisions_on_independent_connections(self):
        from scopeguard.services import decide_change

        self.assertEqual(connection.vendor, "sqlite")
        self.assertFalse(connection.creation.is_in_memory_db(connection.settings_dict["NAME"]))

        owner = get_user_model().objects.create_user(username="concurrent-reviewer")
        project = Project.objects.create(owner=owner, name="並行決策", hourly_rate=1500)
        change = create_evaluation(project)
        clients = [APIClient(), APIClient()]
        for client in clients:
            client.force_login(owner)
        ready = Barrier(2)
        observed_connections = []

        def decide_after_both_reads(candidate, *, status):
            self.assertEqual(candidate.pk, change.pk)
            self.assertEqual(candidate.status, "PENDING")
            self.assertIsNone(candidate.decided_at)
            self.assertIsNotNone(connection.connection)
            observed_connections.append(connection.connection)
            ready.wait(timeout=5)
            return decide_change(candidate, status=status)

        def send_decision(client, status):
            try:
                result = client.post(decision_url(change), {"status": status}, format="json")
                return result.status_code, result.json()
            finally:
                connections.close_all()

        with patch("scopeguard.views.decide_change", side_effect=decide_after_both_reads):
            with ThreadPoolExecutor(max_workers=2) as workers:
                requests = [
                    workers.submit(send_decision, client, status)
                    for client, status in zip(clients, ("ACCEPTED", "REJECTED"))
                ]
                results = [future.result(timeout=10) for future in requests]

        self.assertEqual(len(observed_connections), 2)
        self.assertIsNot(observed_connections[0], observed_connections[1])
        self.assertEqual(sorted(code for code, _ in results), [200, 409])
        winner = next(data for code, data in results if code == 200)
        change.refresh_from_db()
        self.assertEqual(change.status, winner["status"])
        self.assertEqual(change.decided_at, parse_datetime(winner["decided_at"]))
