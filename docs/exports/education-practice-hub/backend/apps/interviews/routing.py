"""WebSocket routes for interviews (spec 09 task 6)."""
from django.urls import re_path

from . import voice_stream

websocket_urlpatterns = [
    re_path(r"ws/interviews/(?P<session_id>\d+)/voice/$", voice_stream.InterviewVoiceConsumer.as_asgi()),
]
