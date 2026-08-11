from rest_framework.routers import DefaultRouter

from .views import ApplicationViewSet, RegistryApplicationViewSet

router = DefaultRouter()
router.register("applications", ApplicationViewSet, basename="application")
router.register("registry/applications", RegistryApplicationViewSet, basename="registry-application")

urlpatterns = router.urls
