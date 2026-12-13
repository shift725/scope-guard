from django.contrib.auth import get_user_model
from django.db import IntegrityError
from rest_framework.test import APITestCase

from scopeguard.models import Project, ScopeItem


class ProjectApiTests(APITestCase):
    projects_url = "/api/v1/projects/"

    def setUp(self):
        self.owner = get_user_model().objects.create_user(username="project-owner")
        self.other = get_user_model().objects.create_user(username="other-owner")
        self.client.force_login(self.owner)

    def project_input(self):
        return {
            "name": "電商網站",
            "description": "第一版",
            "hourly_rate": 1500,
            "scope_items": [
                {"title": "會員登入", "description": "電子郵件與密碼"},
                {"title": "訂單列表", "description": "依日期排列"},
            ],
        }

    def test_create_returns_saved_baseline_and_all_read_paths(self):
        data = self.project_input()
        created = self.client.post(self.projects_url, data, format="json")
        self.assertEqual(created.status_code, 201)
        project = Project.objects.get(pk=created.data["id"])
        self.assertEqual(project.owner, self.owner)
        self.assertEqual((project.name, project.description, project.hourly_rate),
                         (data["name"], data["description"], data["hourly_rate"]))
        rows = list(project.scope_items.order_by("pk").values("id", "title", "description"))
        self.assertEqual([{k: v for k, v in row.items() if k != "id"} for row in rows], data["scope_items"])
        self.assertEqual([row["id"] for row in created.data["scope_items"]], [row["id"] for row in rows])
        detail_url = f"{self.projects_url}{project.pk}/"
        detail = self.client.get(detail_url)
        baseline = self.client.get(detail_url + "scope-items/")
        listing = self.client.get(self.projects_url)
        self.assertEqual([detail.status_code, baseline.status_code, listing.status_code], [200, 200, 200])
        self.assertEqual(detail.data, created.data)
        self.assertEqual(baseline.data, detail.data["scope_items"])
        self.assertEqual(listing.data, [{"id": project.pk, "name": data["name"], "hourly_rate": 1500}])

    def test_invalid_inputs_never_leave_a_project_or_items(self):
        for invalid in [
            {"scope_items": []}, {"scope_items": None}, {"scope_items": {}},
            {"scope_items": [{"title": "有效"}, {"title": "  "}]},
            {"scope_items": [{"title": "有效", "id": 1}]},
            {"scope_items": [{"title": 42}]},
            {"name": "  "}, {"name": "x" * 201}, {"description": "x" * 4001},
            {"hourly_rate": 0}, {"hourly_rate": -1}, {"hourly_rate": 1_000_001},
            {"hourly_rate": True}, {"hourly_rate": 1.5}, {"hourly_rate": "1500"},
            {"owner": self.other.pk}, {"unexpected": "value"},
        ]:
            with self.subTest(fields=list(invalid)):
                response = self.client.post(self.projects_url, self.project_input() | invalid, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertFalse(Project.objects.exists())
                self.assertFalse(ScopeItem.objects.exists())

    def test_rate_bounds_and_optional_descriptions(self):
        for rate in [1, 1_000_000]:
            with self.subTest(rate=rate):
                data = {"name": "邊界", "hourly_rate": rate, "scope_items": [{"title": "基準"}]}
                created = self.client.post(self.projects_url, data, format="json")
                self.assertEqual(created.status_code, 201)
                self.assertEqual(created.data["hourly_rate"], rate)

    def test_missing_required_fields(self):
        for field in ["name", "hourly_rate", "scope_items"]:
            with self.subTest(field=field):
                data = self.project_input()
                del data[field]
                self.assertEqual(self.client.post(self.projects_url, data, format="json").status_code, 400)
        self.assertFalse(Project.objects.exists())

    def test_another_owner_cannot_list_or_read_the_baseline(self):
        project = Project.objects.create(owner=self.other, name="其他專案", hourly_rate=1)
        ScopeItem.objects.create(project=project, title="其他基準")
        self.assertEqual(self.client.get(self.projects_url).data, [])
        detail = f"{self.projects_url}{project.pk}/"
        for url in [detail, detail + "scope-items/"]:
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_anonymous_requests_are_forbidden(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.projects_url).status_code, 403)
        self.assertEqual(self.client.post(self.projects_url, self.project_input(), format="json").status_code, 403)
        self.assertFalse(Project.objects.exists())

    def test_unsupported_project_and_collection_writes_are_rejected(self):
        created = self.client.post(self.projects_url, self.project_input(), format="json")
        self.assertEqual(created.status_code, 201)
        detail = f"{self.projects_url}{created.data['id']}/"
        baseline = detail + "scope-items/"
        for method, url in [("patch", detail), ("delete", detail), ("patch", baseline), ("delete", baseline)]:
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url, {}, format="json")
                self.assertEqual(response.status_code, 405)
        self.assertEqual(self.client.get(baseline).data, created.data["scope_items"])

    def test_child_database_error_rolls_back_the_parent(self):
        from scopeguard.services import create_project

        data = self.project_input()
        data["scope_items"][1]["title"] = ""
        with self.assertRaises(IntegrityError):
            create_project(owner=self.owner, **data)
        self.assertFalse(Project.objects.exists())
        self.assertFalse(ScopeItem.objects.exists())
