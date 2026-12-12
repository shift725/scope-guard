from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    MAX_ESTIMATED_MINUTES,
    ChangeRequest,
    ChangeType,
    DecisionStatus,
    Project,
    ScopeClassification,
    ScopeItem,
)


@transaction.atomic
def create_project(*, owner, name, hourly_rate, scope_items, description=""):
    if not scope_items:
        raise ValueError("專案至少需要一項原始基準。")

    project = Project.objects.create(
        owner=owner,
        name=name,
        description=description,
        hourly_rate=hourly_rate,
    )
    ScopeItem.objects.bulk_create([
        ScopeItem(project=project, title=item["title"], description=item.get("description", ""))
        for item in scope_items
    ])
    return project


def evaluate_change(*, project, title, description, change_type, classification_reason, estimated_minutes, scope_item=None):
    if change_type not in ChangeType.values:
        raise ValidationError({"change_type": "不支援的變更類型。"})
    if type(estimated_minutes) is not int or not 0 <= estimated_minutes <= MAX_ESTIMATED_MINUTES:
        raise ValidationError({"estimated_minutes": "額外工時須為範圍內的整數。"})
    if change_type == ChangeType.ADDITION:
        if scope_item is not None:
            raise ValidationError({"scope_item": "新增功能不可引用原始基準。"})
    elif scope_item is None or not project.scope_items.filter(pk=scope_item).exists():
        raise ValidationError({"scope_item": "請選擇本專案的原始基準。"})

    if change_type == ChangeType.CLARIFICATION:
        if estimated_minutes != 0:
            raise ValidationError({"estimated_minutes": "釐清的額外工時須為零。"})
        classification = ScopeClassification.IN_SCOPE
    else:
        if estimated_minutes == 0:
            raise ValidationError({"estimated_minutes": "額外工時須大於零。"})
        classification = ScopeClassification.OUT_OF_SCOPE

    rate = Project.objects.values_list("hourly_rate", flat=True).get(pk=project.pk)
    fee = (Decimal(rate) * estimated_minutes / 60).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return ChangeRequest.objects.create(
        project=project,
        scope_item_id=scope_item,
        title=title,
        description=description,
        change_type=change_type,
        classification_reason=classification_reason,
        estimated_minutes=estimated_minutes,
        scope_classification=classification,
        hourly_rate_snapshot=rate,
        additional_fee=int(fee),
    )


def decide_change(change, *, status):
    decided_at = timezone.now()
    updated = ChangeRequest.objects.filter(
        pk=change.pk,
        project_id=change.project_id,
        status=DecisionStatus.PENDING,
    ).update(status=status, decided_at=decided_at)
    if updated:
        change.status = status
        change.decided_at = decided_at
    return bool(updated)


def summarize_project(project):
    return project.change_requests.filter(
        status=DecisionStatus.ACCEPTED,
        scope_classification=ScopeClassification.OUT_OF_SCOPE,
    ).aggregate(
        accepted_additional_fee=Sum("additional_fee", default=0),
        accepted_estimated_minutes=Sum("estimated_minutes", default=0),
    )
