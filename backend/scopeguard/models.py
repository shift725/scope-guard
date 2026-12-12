from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


MAX_HOURLY_RATE = 1_000_000
MAX_ESTIMATED_MINUTES = 60_000


class ChangeType(models.TextChoices):
    CLARIFICATION = "CLARIFICATION", "釐清"
    MODIFICATION = "MODIFICATION", "修改"
    ADDITION = "ADDITION", "新增"


class ScopeClassification(models.TextChoices):
    IN_SCOPE = "IN_SCOPE", "約定範圍內"
    OUT_OF_SCOPE = "OUT_OF_SCOPE", "超出約定範圍"


class DecisionStatus(models.TextChoices):
    PENDING = "PENDING", "待決定"
    ACCEPTED = "ACCEPTED", "已接受"
    REJECTED = "REJECTED", "已拒絕"


class Project(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="projects")
    name = models.CharField(max_length=200)
    description = models.TextField(max_length=4000, blank=True)
    hourly_rate = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(MAX_HOURLY_RATE)],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~models.Q(name=""), name="project_name_not_empty"),
            models.CheckConstraint(
                condition=models.Q(hourly_rate__range=(1, MAX_HOURLY_RATE)),
                name="project_hourly_rate_range",
            ),
        ]


class ScopeItem(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="scope_items")
    title = models.CharField(max_length=200)
    description = models.TextField(max_length=4000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~models.Q(title=""), name="scope_item_title_not_empty"),
        ]


class ChangeRequest(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="change_requests")
    scope_item = models.ForeignKey(
        ScopeItem, on_delete=models.PROTECT, related_name="change_requests", null=True, blank=True,
    )
    title = models.CharField(max_length=200)
    description = models.TextField(max_length=4000)
    change_type = models.CharField(max_length=16, choices=ChangeType.choices)
    classification_reason = models.TextField(max_length=4000)
    estimated_minutes = models.PositiveIntegerField(validators=[MaxValueValidator(MAX_ESTIMATED_MINUTES)])
    scope_classification = models.CharField(max_length=16, choices=ScopeClassification.choices)
    hourly_rate_snapshot = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(MAX_HOURLY_RATE)],
    )
    additional_fee = models.PositiveIntegerField()
    status = models.CharField(max_length=8, choices=DecisionStatus.choices, default=DecisionStatus.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~models.Q(title=""), name="change_title_not_empty"),
            models.CheckConstraint(
                condition=models.Q(hourly_rate_snapshot__range=(1, MAX_HOURLY_RATE)),
                name="change_rate_snapshot_range",
            ),
            models.CheckConstraint(
                condition=models.Q(estimated_minutes__lte=MAX_ESTIMATED_MINUTES),
                name="change_minutes_limit",
            ),
            models.CheckConstraint(
                condition=models.Q(change_type__in=ChangeType.values),
                name="change_type_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(scope_classification__in=ScopeClassification.values),
                name="change_classification_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status=DecisionStatus.PENDING, decided_at__isnull=True)
                    | models.Q(
                        status__in=[DecisionStatus.ACCEPTED, DecisionStatus.REJECTED],
                        decided_at__isnull=False,
                    )
                ),
                name="change_status_decision_time",
            ),
        ]
