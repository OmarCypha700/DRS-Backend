from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsApplicant(BasePermission):
    message = "Only applicants may perform this action."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_applicant)


class IsRegistryOfficer(BasePermission):
    message = "Only registry officers may perform this action."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_registry_officer)


class IsOwner(BasePermission):
    """Object-level: the requesting user must be the object's owner.

    Looks for an `applicant` attribute first (Application), falling back to `user`.
    """

    message = "You do not have permission to access this resource."

    def has_object_permission(self, request, view, obj):
        owner = getattr(obj, "applicant", None) or getattr(obj, "user", None)
        return owner == request.user


class IsSameInstitution(BasePermission):
    """Object-level: blocks cross-tenant access even if an id is guessed."""

    message = "This resource does not belong to your institution."

    def has_object_permission(self, request, view, obj):
        institution = getattr(obj, "institution", None)
        return institution is not None and institution == getattr(request.user, "institution", None)


class ReadOnly(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS
