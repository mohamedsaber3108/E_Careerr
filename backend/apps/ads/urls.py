from django.urls import path

from apps.ads.views import ClickView, ImpressionView, ServeView

urlpatterns = [
    path("serve/", ServeView.as_view(), name="ads-serve"),
    path("impression/", ImpressionView.as_view(), name="ads-impression"),
    path("click/<int:creative_id>/", ClickView.as_view(), name="ads-click"),
]
