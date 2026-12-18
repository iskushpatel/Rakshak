from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import TemplateView
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

@api_view(["GET"])
@permission_classes([AllowAny])
def health(_request):
    return Response({"status": "ok", "service": "rakshak-api"})

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health),
    path("api/journeys/", include("apps.journeys.urls")),
    re_path(r"^(?!api/|admin/|static/).*", TemplateView.as_view(template_name="index.html")),
]
