from collections.abc import Mapping

from django.db import models
from drf_spectacular.extensions import OpenApiSerializerExtension
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import ChangeRequest, DecisionStatus, Project, ScopeItem


class TextInput(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class IntegerInput(serializers.IntegerField):
    def to_internal_value(self, data):
        if type(data) is not int:
            self.fail("invalid")
        return super().to_internal_value(data)


class InputSerializer(serializers.ModelSerializer):
    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        models.CharField: TextInput,
        models.TextField: TextInput,
        models.PositiveIntegerField: IntegerInput,
    }

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown = data.keys() - self.fields.keys()
            if unknown:
                raise serializers.ValidationError({key: ["此欄位不可寫入。"] for key in sorted(unknown)})
        return super().to_internal_value(data)


class InputSerializerSchema(OpenApiSerializerExtension):
    target_class = InputSerializer
    match_subclasses = True

    def map_serializer(self, auto_schema, direction):
        schema = auto_schema._map_serializer(self.target, direction, bypass_extensions=True)
        if direction == "request":
            schema["additionalProperties"] = False
            for name, field in self.target.fields.items():
                if isinstance(field, serializers.ListSerializer) and not field.allow_empty:
                    schema["properties"][name]["minItems"] = 1
        return schema


class ScopeItemInput(InputSerializer):
    class Meta:
        model = ScopeItem
        fields = ("title", "description")


class ProjectInput(InputSerializer):
    scope_items = ScopeItemInput(many=True, allow_empty=False)

    class Meta:
        model = Project
        fields = ("name", "description", "hourly_rate", "scope_items")


class ScopeItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScopeItem
        fields = ("id", "title", "description", "created_at")


class ProjectSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ("id", "name", "hourly_rate")


class ProjectDetailSerializer(serializers.ModelSerializer):
    scope_items = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = ("id", "name", "description", "hourly_rate", "created_at", "updated_at", "scope_items")

    @extend_schema_field(ScopeItemSerializer(many=True))
    def get_scope_items(self, project):
        return ScopeItemSerializer(project.scope_items.order_by("pk"), many=True).data


class ChangeRequestInput(InputSerializer):
    scope_item = IntegerInput(required=False, allow_null=True, min_value=1, max_value=2**63 - 1)

    class Meta:
        model = ChangeRequest
        fields = ("title", "description", "change_type", "classification_reason", "estimated_minutes", "scope_item")


class ChangeRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChangeRequest
        fields = (
            "id", "project", "scope_item", "title", "description", "change_type", "classification_reason",
            "estimated_minutes", "scope_classification", "hourly_rate_snapshot", "additional_fee",
            "status", "created_at", "decided_at",
        )
        read_only_fields = fields


class DecisionInput(InputSerializer):
    status = serializers.ChoiceField(choices=[DecisionStatus.ACCEPTED, DecisionStatus.REJECTED])

    class Meta:
        model = ChangeRequest
        fields = ("status",)


class AcceptedWorkSerializer(serializers.Serializer):
    accepted_additional_fee = serializers.IntegerField(read_only=True)
    accepted_estimated_minutes = serializers.IntegerField(read_only=True)


class ApiErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    fields = serializers.DictField()
