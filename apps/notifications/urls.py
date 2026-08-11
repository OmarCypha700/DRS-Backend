from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import NotificationViewSet, PushSubscriptionView

router = DefaultRouter()
router.register("notifications", NotificationViewSet, basename="notification")

urlpatterns = [
    # Must come before router.urls — NotificationViewSet's detail route
    # (`notifications/<pk>/`) would otherwise swallow this first and try to
    # look up a Notification with pk="push-subscriptions".
    path("notifications/push-subscriptions/", PushSubscriptionView.as_view(), name="push-subscription"),
] + router.urls
