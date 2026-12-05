# Design — 09 Monitoring, Security, Voice & Release
- Synthetic monitor as a Celery task running Playwright in a separate worker image; results stored in `monitoring` models.
- Auth cookie migration in `apps/accounts` + `frontend/src/services/client.ts` (`credentials: "include"`, CSRF), feature-flagged.
- Voice: `apps/interviews/voice/` provider interface; Pipecat service runs as a separate process (WebSocket/WebRTC) behind nginx (`deploy/nginx-websocket.conf`).
