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


class ScopeItemConflict(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _require_unreferenced_scope_item(item):
    if item.change_requests.exists():
        raise ScopeItemConflict("scope_item_referenced", "此基準已被變更評估引用。")


def update_scope_item(item, changes):
    _require_unreferenced_scope_item(item)
    for field, value in changes.items():
        setattr(item, field, value)
    item.save(update_fields=changes)
    return item


def delete_scope_item(item):
    _require_unreferenced_scope_item(item)
    if not ScopeItem.objects.filter(project_id=item.project_id).exclude(pk=item.pk).exists():
        raise ScopeItemConflict("last_scope_item", "專案至少須保留一項原始基準。")
    item.delete()


def _assessment(*, project_id, change_type, estimated_minutes, scope_item, hourly_rate):
    if change_type not in ChangeType.values:
        raise ValidationError({"change_type": "不支援的變更類型。"})
    if type(estimated_minutes) is not int or not 0 <= estimated_minutes <= MAX_ESTIMATED_MINUTES:
        raise ValidationError({"estimated_minutes": "額外工時須為範圍內的整數。"})
    if change_type == ChangeType.ADDITION:
        if scope_item is not None:
            raise ValidationError({"scope_item": "新增功能不可引用原始基準。"})
    elif scope_item is None or not ScopeItem.objects.filter(project_id=project_id, pk=scope_item).exists():
        raise ValidationError({"scope_item": "請選擇本專案的原始基準。"})

    if change_type == ChangeType.CLARIFICATION:
        if estimated_minutes != 0:
            raise ValidationError({"estimated_minutes": "釐清的額外工時須為零。"})
        classification = ScopeClassification.IN_SCOPE
    else:
        if estimated_minutes == 0:
            raise ValidationError({"estimated_minutes": "額外工時須大於零。"})
        classification = ScopeClassification.OUT_OF_SCOPE

    fee = (Decimal(hourly_rate) * estimated_minutes / 60).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return classification, int(fee)


@transaction.atomic
def evaluate_change(*, project, title, description, change_type, classification_reason, estimated_minutes, scope_item=None):
    rate = Project.objects.values_list("hourly_rate", flat=True).get(pk=project.pk)
    classification, fee = _assessment(
        project_id=project.pk,
        change_type=change_type,
        estimated_minutes=estimated_minutes,
        scope_item=scope_item,
        hourly_rate=rate,
    )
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
        additional_fee=fee,
    )


def _pending_assessment(change):
    return ChangeRequest.objects.filter(
        pk=change.pk,
        project_id=change.project_id,
        status=DecisionStatus.PENDING,
    )


def update_pending_assessment(change, fields):
    values = dict(fields)
    scope_item_id = values.pop("scope_item", change.scope_item_id)
    classification, fee = _assessment(
        project_id=change.project_id,
        change_type=values.get("change_type", change.change_type),
        estimated_minutes=values.get("estimated_minutes", change.estimated_minutes),
        scope_item=scope_item_id,
        hourly_rate=change.hourly_rate_snapshot,
    )
    updated = _pending_assessment(change).update(
        **values,
        scope_item_id=scope_item_id,
        scope_classification=classification,
        additional_fee=fee,
    )
    if updated:
        change.refresh_from_db()
    return bool(updated)


def delete_pending_assessment(change):
    deleted, _ = _pending_assessment(change).delete()
    return bool(deleted)


def decide_change(change, *, status):
    updated = _pending_assessment(change).update(status=status, decided_at=timezone.now())
    if updated:
        change.refresh_from_db()
    return bool(updated)


def summarize_project(project):
    return project.change_requests.filter(
        status=DecisionStatus.ACCEPTED,
        scope_classification=ScopeClassification.OUT_OF_SCOPE,
    ).aggregate(
        accepted_additional_fee=Sum("additional_fee", default=0),
        accepted_estimated_minutes=Sum("estimated_minutes", default=0),
    )
