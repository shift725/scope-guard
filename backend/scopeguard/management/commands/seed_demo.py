import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from scopeguard.models import ChangeType, Project
from scopeguard.services import create_project, evaluate_change


DEMO_ACCOUNTS = (
    ("scopeguard-demo-a", "SCOPEGUARD_DEMO_PASSWORD_A"),
    ("scopeguard-demo-b", "SCOPEGUARD_DEMO_PASSWORD_B"),
)
DEMO_LAST_NAME = "ScopeGuard Demo"
DEMO_PROJECT_NAME = "某電商網站開發專案"
DEMO_PROJECT_DESCRIPTION = "展示原始約定如何用於評估電商網站的後續需求。"
LOGIN_BASELINE = "Email 與密碼登入"
CLARIFICATION_TITLE = "調整登入欄位提示文字"
DEMO_SCOPE_ITEMS = (
    {"title": LOGIN_BASELINE, "description": "使用 Email 與密碼登入會員帳號。"},
    {"title": "商品列表與搜尋", "description": "列出商品，支援依關鍵字搜尋。"},
    {"title": "訂單列表", "description": "顯示訂單編號、日期及狀態。"},
)
DEMO_ADDITIONS = (
    {
        "title": "新增 Google OAuth 登入",
        "description": "會員可使用 Google 帳號登入。",
        "classification_reason": "原約定只包含 Email 與密碼登入。",
        "estimated_minutes": 240,
    },
    {
        "title": "新增訂單 Excel 匯出",
        "description": "可將目前的訂單資料匯出成 Excel。",
        "classification_reason": "原約定只包含畫面上的訂單列表。",
        "estimated_minutes": 180,
    },
)


def verify_demo_project(owner):
    try:
        project = owner.projects.get(name=DEMO_PROJECT_NAME, description=DEMO_PROJECT_DESCRIPTION)
    except (Project.DoesNotExist, Project.MultipleObjectsReturned) as exc:
        raise CommandError("無法識別唯一的示範專案。請檢查目前的資料庫。") from exc

    baseline_titles = {item["title"] for item in DEMO_SCOPE_ITEMS}
    change_titles = {item["title"] for item in DEMO_ADDITIONS}
    change_titles.add(CLARIFICATION_TITLE)
    if not (
        baseline_titles.issubset(project.scope_items.values_list("title", flat=True))
        and change_titles.issubset(project.change_requests.values_list("title", flat=True))
    ):
        raise CommandError("示範基準或變更不完整。請檢查目前的資料庫。")


def demo_password(variable):
    password = os.environ.get(variable, "")
    if not password.strip():
        raise CommandError(f"首次建立示範資料前，請設定環境變數 {variable}。")
    return password


@transaction.atomic
def seed_demo():
    user_model = get_user_model()
    usernames = [username for username, _ in DEMO_ACCOUNTS]
    existing = user_model.objects.in_bulk(usernames, field_name="username")

    if existing:
        if len(existing) != len(usernames) or any(
            user.last_name != DEMO_LAST_NAME or not user.is_active or user.is_staff or user.is_superuser
            for user in existing.values()
        ):
            raise CommandError("保留的示範帳號已被占用，或既有示範帳號不完整。請檢查目前的資料庫。")
        verify_demo_project(existing[usernames[0]])
        return False

    owner, _ = [
        user_model.objects.create_user(
            username=username,
            password=demo_password(variable),
            last_name=DEMO_LAST_NAME,
        )
        for username, variable in DEMO_ACCOUNTS
    ]
    project = create_project(
        owner=owner,
        name=DEMO_PROJECT_NAME,
        description=DEMO_PROJECT_DESCRIPTION,
        hourly_rate=1500,
        scope_items=DEMO_SCOPE_ITEMS,
    )
    evaluate_change(
        project=project,
        title=CLARIFICATION_TITLE,
        description="將 Email 欄位的提示改為「請輸入會員 Email」。",
        change_type=ChangeType.CLARIFICATION,
        classification_reason="原約定已包含登入，本次只釐清欄位提示。",
        scope_item=project.scope_items.get(title=LOGIN_BASELINE).pk,
        estimated_minutes=0,
    )
    for addition in DEMO_ADDITIONS:
        evaluate_change(project=project, change_type=ChangeType.ADDITION, **addition)
    return True


class Command(BaseCommand):
    help = "建立本機展示用的兩個一般帳號、電商專案與需求變更。"

    def handle(self, *args, **options):
        if seed_demo():
            self.stdout.write(self.style.SUCCESS("已建立 ScopeGuard 示範資料。"))
        else:
            self.stdout.write("已保留既有 ScopeGuard 示範資料。")
        self.stdout.write("示範帳號為 scopeguard-demo-a 與 scopeguard-demo-b。")
