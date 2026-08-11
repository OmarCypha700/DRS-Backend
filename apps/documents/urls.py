from rest_framework.routers import DefaultRouter

from .views import DocumentTypeViewSet

router = DefaultRouter()
router.register("document-types", DocumentTypeViewSet, basename="document-type")

urlpatterns = router.urls
