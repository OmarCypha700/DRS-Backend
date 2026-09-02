from rest_framework.routers import DefaultRouter

from .views import DocumentTypeViewSet, ProgramViewSet

router = DefaultRouter()
router.register("document-types", DocumentTypeViewSet, basename="document-type")
router.register("programs", ProgramViewSet, basename="program")

urlpatterns = router.urls
