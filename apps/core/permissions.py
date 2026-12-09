from rest_framework.permissions import SAFE_METHODS, BasePermission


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


class ReadOnly(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS
