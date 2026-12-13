from django.contrib.auth.decorators import login_required
from django.urls import include, path, reverse_lazy
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from scopeguard.views import (
    ChangeRequestDecisionView,
    ChangeRequestDetailView,
    ProjectAcceptedWorkView,
    ProjectChangesView,
    ProjectDetailView,
    ProjectListCreateView,
    ScopeItemListView,
    ScopeItemMaintenanceView,
    SessionLogoutView,
)


urlpatterns = [
    path("api/v1/projects/", ProjectListCreateView.as_view(), name="project-list"),
    path("api/v1/projects/<int:pk>/", ProjectDetailView.as_view(), name="project-detail"),
    path("api/v1/projects/<int:pk>/scope-items/", ScopeItemListView.as_view(), name="scope-item-list"),
    path(
        "api/v1/projects/<int:project_id>/scope-items/<int:item_id>/",
        ScopeItemMaintenanceView.as_view(), name="scope-item-maintenance",
    ),
    path("api/v1/projects/<int:pk>/change-requests/", ProjectChangesView.as_view(), name="project-changes"),
    path("api/v1/change-requests/<int:pk>/", ChangeRequestDetailView.as_view(), name="change-detail"),
    path("api/v1/change-requests/<int:pk>/decision/", ChangeRequestDecisionView.as_view(), name="change-decision"),
    path("api/v1/projects/<int:pk>/summary/", ProjectAcceptedWorkView.as_view(), name="project-summary"),
    path("api/v1/session/logout/", SessionLogoutView.as_view(), name="session-logout"),
    path("api-auth/", include("rest_framework.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="openapi-schema"),
    path(
        "api/docs/",
        login_required(
            SpectacularSwaggerView.as_view(url_name="openapi-schema"),
            login_url=reverse_lazy("rest_framework:login"),
        ),
        name="swagger-ui",
    ),
]
