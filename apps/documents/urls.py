from rest_framework.routers import DefaultRouter

from .views import DocumentTypeViewSet, ProgramViewSet, RegistryDocumentTypeViewSet, RegistryProgramViewSet

router = DefaultRouter()
router.register("document-types", DocumentTypeViewSet, basename="document-type")
router.register("programs", ProgramViewSet, basename="program")
router.register("registry/document-types", RegistryDocumentTypeViewSet, basename="registry-document-type")
router.register("registry/programs", RegistryProgramViewSet, basename="registry-program")

urlpatterns = router.urls
