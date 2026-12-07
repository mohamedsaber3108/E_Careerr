"""
ASGI config for WebSocket support with Django Channels.
"""
import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from channels.security.websocket import AllowedHostsOriginValidator

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')

django_asgi_app = get_asgi_application()

from apps.accounts.ws_auth import JWTCookieAuthMiddleware
from apps.interviews.routing import websocket_urlpatterns as interview_websocket_urlpatterns
from apps.rashid.routing import websocket_urlpatterns

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": AllowedHostsOriginValidator(
        AuthMiddlewareStack(
            JWTCookieAuthMiddleware(
                URLRouter(
                    websocket_urlpatterns + interview_websocket_urlpatterns
                )
            )
        )
    ),
})