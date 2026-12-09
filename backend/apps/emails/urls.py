"""
Email app URL routes.
"""

from django.urls import path
from .views import TrackOpenView, TrackClickView, UnsubscribeView, EmailPreviewView, CenterUnsubscribeView
from .ses_webhook import ses_webhook

app_name = 'emails'

urlpatterns = [
    # Email tracking
    path('track/<uuid:tracking_id>/', TrackOpenView.as_view(), name='track_open'),
    path('click/<uuid:tracking_id>/', TrackClickView.as_view(), name='track_click'),
    
    # Unsubscribe
    path('unsubscribe/<str:token>/', UnsubscribeView.as_view(), name='unsubscribe'),
    
    path('u/<str:token>/', CenterUnsubscribeView.as_view(), name='center_unsubscribe'),
    path('ses-webhook/', ses_webhook, name='ses_webhook'),

    # Admin preview
    path('preview/<int:template_id>/', EmailPreviewView.as_view(), name='preview'),
]