from django.contrib.auth import logout
from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.exceptions import APIException, NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ChangeRequest, DecisionStatus, Project, ScopeItem
from .serializers import (
    AcceptedWorkSerializer,
    ApiErrorSerializer,
    ChangeRequestInput,
    ChangeRequestSerializer,
    DecisionInput,
    ProjectDetailSerializer,
    ProjectInput,
    ProjectSummarySerializer,
    ScopeItemInput,
    ScopeItemSerializer,
)
from .services import (
    ScopeItemConflict,
    create_project,
    decide_change,
    delete_pending_assessment,
    delete_scope_item,
    evaluate_change,
    summarize_project,
    update_pending_assessment,
    update_scope_item,
)


FORBIDDEN = OpenApiResponse(ApiErrorSerializer, "需要登入或 CSRF 驗證失敗。")
NOT_FOUND = OpenApiResponse(ApiErrorSerializer, "找不到目前帳號可存取的資源。")
INVALID_INPUT = OpenApiResponse(ApiErrorSerializer, "請求內容或欄位驗證失敗。")
DECISION_CONFLICT = OpenApiResponse(ApiErrorSerializer, "變更已有決策。")
SCOPE_ITEM_CONFLICT = OpenApiResponse(ApiErrorSerializer, "基準已被引用，或專案須保留最後一項基準。")


class SessionLogoutView(APIView):
    @extend_schema(
        summary="結束目前的登入工作階段",
        request=None,
        responses={204: None, 403: FORBIDDEN},
    )
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    get=extend_schema(summary="列出本人專案", responses={200: ProjectSummarySerializer(many=True), 403: FORBIDDEN}),
    post=extend_schema(
        summary="建立專案與原始基準",
        request={"application/json": ProjectInput},
        responses={201: ProjectDetailSerializer, 400: INVALID_INPUT, 403: FORBIDDEN},
        examples=[OpenApiExample(
            "附原始基準的電商專案",
            request_only=True,
            value={"name": "電商網站", "hourly_rate": 1500, "scope_items": [{"title": "訂單列表"}]},
        )],
    ),
)
class ProjectListCreateView(generics.ListCreateAPIView):
    queryset = Project.objects.none()

    def get_queryset(self):
        return self.request.user.projects.order_by("pk")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ProjectInput
        return ProjectSummarySerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project = create_project(owner=request.user, **serializer.validated_data)
        return Response(ProjectDetailSerializer(project).data, status=status.HTTP_201_CREATED)


@extend_schema_view(get=extend_schema(
    summary="讀取專案與原始基準",
    responses={200: ProjectDetailSerializer, 403: FORBIDDEN, 404: NOT_FOUND},
))
class ProjectDetailView(generics.RetrieveAPIView):
    queryset = Project.objects.none()
    serializer_class = ProjectDetailSerializer

    def get_queryset(self):
        return self.request.user.projects.all()


@extend_schema_view(
    get=extend_schema(
        summary="列出原始基準項目",
        responses={200: ScopeItemSerializer(many=True), 403: FORBIDDEN, 404: NOT_FOUND},
    ),
    post=extend_schema(
        summary="在既有專案新增原始基準",
        request={"application/json": ScopeItemInput},
        responses={201: ScopeItemSerializer, 400: INVALID_INPUT, 403: FORBIDDEN, 404: NOT_FOUND},
    ),
)
class ScopeItemListView(generics.ListCreateAPIView):
    queryset = ScopeItem.objects.none()
    serializer_class = ScopeItemSerializer

    def get_project(self):
        return get_object_or_404(self.request.user.projects, pk=self.kwargs["pk"])

    def get_queryset(self):
        return self.get_project().scope_items.order_by("pk")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ScopeItemInput
        return super().get_serializer_class()

    def create(self, request, *args, **kwargs):
        project = self.get_project()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = serializer.save(project=project)
        return Response(ScopeItemSerializer(item).data, status=status.HTTP_201_CREATED)


class ScopeItemWriteConflict(APIException):
    status_code = status.HTTP_409_CONFLICT


class ScopeItemMaintenanceView(generics.GenericAPIView):
    queryset = ScopeItem.objects.none()
    serializer_class = ScopeItemInput
    lookup_url_kwarg = "item_id"

    def get_queryset(self):
        return ScopeItem.objects.filter(project_id=self.kwargs["project_id"], project__owner=self.request.user)

    @extend_schema(
        summary="修改未被引用的原始基準",
        request={"application/json": ScopeItemInput},
        responses={
            200: ScopeItemSerializer, 400: INVALID_INPUT, 403: FORBIDDEN,
            404: NOT_FOUND, 409: SCOPE_ITEM_CONFLICT,
        },
    )
    @transaction.atomic
    def patch(self, request, *args, **kwargs):
        item = self.get_object()
        serializer = self.get_serializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError("請提供要修改的標題或說明。")
        try:
            updated = update_scope_item(item, serializer.validated_data)
        except ScopeItemConflict as exc:
            raise ScopeItemWriteConflict(str(exc), code=exc.code) from exc
        return Response(ScopeItemSerializer(updated).data)

    @extend_schema(
        summary="刪除未被引用的原始基準",
        request=None,
        responses={204: None, 403: FORBIDDEN, 404: NOT_FOUND, 409: SCOPE_ITEM_CONFLICT},
    )
    @transaction.atomic
    def delete(self, request, *args, **kwargs):
        try:
            delete_scope_item(self.get_object())
        except ScopeItemConflict as exc:
            raise ScopeItemWriteConflict(str(exc), code=exc.code) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    get=extend_schema(
        summary="列出專案的變更評估",
        responses={200: ChangeRequestSerializer(many=True), 403: FORBIDDEN, 404: NOT_FOUND},
    ),
    post=extend_schema(
        summary="登記並評估需求變更",
        description=(
            "CLARIFICATION 須引用本專案基準且額外工時為 0。"
            "MODIFICATION 須引用本專案基準且額外工時大於 0。"
            "ADDITION 的基準留空，額外工時須大於 0。"
        ),
        request={"application/json": ChangeRequestInput},
        responses={201: ChangeRequestSerializer, 400: INVALID_INPUT, 403: FORBIDDEN, 404: NOT_FOUND},
        examples=[OpenApiExample(
            "新增訂單匯出",
            request_only=True,
            value={
                "title": "新增訂單匯出",
                "description": "提供 Excel 匯出。",
                "change_type": "ADDITION",
                "classification_reason": "原始約定只含訂單列表。",
                "estimated_minutes": 180,
                "scope_item": None,
            },
        )],
    ),
)
class ProjectChangesView(generics.ListCreateAPIView):
    queryset = ChangeRequest.objects.none()

    def get_project(self):
        return get_object_or_404(self.request.user.projects, pk=self.kwargs["pk"])

    def get_queryset(self):
        return self.get_project().change_requests.order_by("pk")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ChangeRequestInput
        return ChangeRequestSerializer

    def create(self, request, *args, **kwargs):
        project = self.get_project()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            change = evaluate_change(project=project, **serializer.validated_data)
        except ModelValidationError as exc:
            raise ValidationError(exc.message_dict) from exc
        return Response(ChangeRequestSerializer(change).data, status=status.HTTP_201_CREATED)


@extend_schema_view(get=extend_schema(
    summary="讀取變更評估與決策紀錄",
    responses={200: ChangeRequestSerializer, 403: FORBIDDEN, 404: NOT_FOUND},
))
class ChangeRequestDetailView(generics.RetrieveAPIView):
    queryset = ChangeRequest.objects.none()
    serializer_class = ChangeRequestSerializer

    def get_queryset(self):
        return ChangeRequest.objects.filter(project__owner=self.request.user)

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return ChangeRequestInput
        return super().get_serializer_class()

    @extend_schema(
        summary="修改待決變更評估",
        description="至少提供一個欄位，後端依原費率快照重新判定並計價。",
        request={"application/json": ChangeRequestInput},
        responses={
            200: ChangeRequestSerializer, 400: INVALID_INPUT, 403: FORBIDDEN,
            404: NOT_FOUND, 409: DECISION_CONFLICT,
        },
    )
    @transaction.atomic
    def patch(self, request, *args, **kwargs):
        change = self.get_object()
        if change.status != DecisionStatus.PENDING:
            raise DecisionConflict()
        serializer = self.get_serializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            raise ValidationError("請提供至少一個要修改的欄位。")
        try:
            updated = update_pending_assessment(change, serializer.validated_data)
        except ModelValidationError as exc:
            raise ValidationError(exc.message_dict) from exc
        if not updated:
            raise DecisionConflict()
        return Response(ChangeRequestSerializer(change).data)

    @extend_schema(
        summary="刪除待決變更評估",
        request=None,
        responses={204: None, 403: FORBIDDEN, 404: NOT_FOUND, 409: DECISION_CONFLICT},
    )
    @transaction.atomic
    def delete(self, request, *args, **kwargs):
        if not delete_pending_assessment(self.get_object()):
            raise DecisionConflict()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DecisionConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "這筆變更已完成決策。"
    default_code = "decision_conflict"


class ChangeRequestDecisionView(generics.GenericAPIView):
    queryset = ChangeRequest.objects.none()
    serializer_class = DecisionInput

    def get_queryset(self):
        return ChangeRequest.objects.filter(project__owner=self.request.user)

    @extend_schema(
        summary="記錄接受或拒絕的決策",
        request={"application/json": DecisionInput},
        responses={
            200: ChangeRequestSerializer, 400: INVALID_INPUT, 403: FORBIDDEN,
            404: NOT_FOUND, 409: DECISION_CONFLICT,
        },
        examples=[OpenApiExample("接受變更", request_only=True, value={"status": "ACCEPTED"})],
    )
    def post(self, request, *args, **kwargs):
        change = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not decide_change(change, **serializer.validated_data):
            if not self.get_queryset().filter(pk=change.pk).exists():
                raise NotFound()
            raise DecisionConflict()
        return Response(ChangeRequestSerializer(change).data)


class ProjectAcceptedWorkView(generics.GenericAPIView):
    queryset = Project.objects.none()
    serializer_class = AcceptedWorkSerializer

    def get_queryset(self):
        return self.request.user.projects.all()

    @extend_schema(
        summary="加總已接受的追加費用與工時",
        responses={200: AcceptedWorkSerializer, 403: FORBIDDEN, 404: NOT_FOUND},
    )
    def get(self, request, *args, **kwargs):
        summary = summarize_project(self.get_object())
        return Response(self.get_serializer(summary).data)
