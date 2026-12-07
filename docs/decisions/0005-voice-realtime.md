# 0005. Real-time voice interviews: in-house WebSocket on the provider interface

Status: accepted (builds on 0004; supersedes its "Pipecat later" plan for this release).
Spec: 09 task 6 (Req 3.1). Switch: `voice_realtime`, default OFF (also needs `voice`).

## Choice

An in-house WebSocket path, `ws/interviews/<session_id>/voice/`, on the existing voice provider interface
(`StreamingSpeechToTextProvider` next to `SpeechToTextProvider`), AWS Transcribe streaming first through the
optional `amazon-transcribe==0.6.2` (Apache-2.0, Python 3.8+, `requirements/voice-realtime.txt`). Pipecat
(BSD-2, Python 3.10+, large dependency tree) is not added.

## Why

1. Cost and footprint: no new vendor, no new process and no WebRTC/TURN service. Same AWS account and
   Transcribe streaming price as the batch path; one small optional package, and the feature turns itself off
   when it is missing.
2. Fit: Django Channels already runs the Rashid socket. The socket reuses the gateway voice route, the
   entitlement check, the size and length caps and text fallback. Audio stays in memory and is never stored,
   so nothing is left to delete. Pipecat would need its own pipeline process and a second route to the gateway.
3. Arabic: Transcribe streaming supports `ar-SA`, the same model as today, so quality is unchanged (Egyptian
   dialect gap per 0004 still applies). Pipecat adds no Arabic model of its own; it would only wrap one.
   Revisit Pipecat if turn-taking, barge-in or WebRTC are needed; a second provider is one registered class.

## Not done

Browser client (PCM capture and the socket in `InterviewPractice.tsx`) is a separate change. Until then the
socket is reachable only by API clients and the UI keeps using the upload route.
