from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.accounts.officers import DeactivateOfficerView, OfficerListView, ReactivateOfficerView, ResendInviteView
from apps.accounts.views import ProfileView
from apps.core.views import BrandColorView, BrandingView, HealthCheckView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", HealthCheckView.as_view(), name="health-check"),
    path("api/v1/branding/", BrandingView.as_view(), name="branding"),
    path("api/v1/branding/color/", BrandColorView.as_view(), name="branding-color"),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/profile/", ProfileView.as_view(), name="profile"),
    path("api/v1/registry/officers/", OfficerListView.as_view(), name="officer-list"),
    path("api/v1/registry/officers/<uuid:pk>/resend/", ResendInviteView.as_view(), name="officer-resend"),
    path("api/v1/registry/officers/<uuid:pk>/deactivate/", DeactivateOfficerView.as_view(), name="officer-deactivate"),
    path("api/v1/registry/officers/<uuid:pk>/reactivate/", ReactivateOfficerView.as_view(), name="officer-reactivate"),
    path("api/v1/", include("apps.documents.urls")),
    path("api/v1/", include("apps.applications.urls")),
    path("api/v1/", include("apps.payments.urls")),
    path("api/v1/", include("apps.notifications.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
