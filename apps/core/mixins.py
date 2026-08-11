class InstitutionScopedQuerySetMixin:
    """Scopes a ViewSet's queryset to request.user.institution.

    Applied to every tenant-owned resource so cross-institution data is
    unreachable through a shared endpoint, regardless of the requested id.
    """

    def get_queryset(self):
        qs = super().get_queryset()
        institution = getattr(self.request.user, "institution", None)
        return qs.filter(institution=institution) if institution else qs.none()
