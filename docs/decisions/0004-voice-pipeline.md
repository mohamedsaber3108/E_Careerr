# 0004. Voice pipeline: provider interface now, Pipecat later

Status: accepted for the interface; Pipecat is proposed and needs an owner decision.
Spec: 09 task 6 (Req 3.1).

## Context

Interview voice used AWS Transcribe (speech to text), Polly (text to speech) and S3 for the audio hand-off,
hard-wired in `backend/apps/interviews/voice_service.py`. The gateway already lists `voice_stt` and
`voice_tts` routes in the admin, but only AWS was wired.

## Decision (done in this change)

1. `apps/intelligence/gateway/voice.py` defines two interfaces: `SpeechToTextProvider.transcribe(audio,
   language)` and `TextToSpeechProvider.synthesize(text, language)`.
2. The AWS code moved there unchanged in behaviour as `AwsSpeechToText` and `AwsTextToSpeech`, the first
   provider and the default. The raw-audio cleanup on every exit path (directive item 17) is kept.
3. The provider is chosen by the existing gateway config: the active route for task `voice_stt` or
   `voice_tts` names it. No route or gateway off: AWS. A route naming a provider that is not registered
   fails closed (the call returns no audio or transcript, and the usage row records the error). It never
   falls back to another vendor, so audio is never sent somewhere the admin did not choose.
4. A new provider is added with `register_stt(name, factory)` / `register_tts(name, factory)`. There is no
   second config.
5. `apps/intelligence/gateway/voice_eval.py` computes WER and CER on Arabic after normalisation
   (diacritics, tatweel, alef/yaa/taa-marbuta variants, Arabic digits). Tests run it against a mock provider
   and a five-case Arabic set in `backend/apps/interviews/tests/fixtures/arabic_voice_eval.json`. No network.

## Plan for Pipecat (not added; no dependency change in this task)

Pipecat is a Python framework for real-time voice agents (audio transport, VAD, STT, LLM, TTS in one
streaming pipeline). Today's flow is request/response: upload the whole answer, transcribe, evaluate,
synthesise the next question. Pipecat would give streaming turn-taking.

Steps, each its own change:

1. Spike: build a Pipecat pipeline in a separate process (not in the Django worker) whose STT and TTS
   services are adapters over the two interfaces above, and whose LLM turn goes through the gateway
   (`task` route), so there is still one gateway.
2. Run the Arabic harness against each candidate STT (AWS Transcribe `ar-SA`, plus the candidates below)
   on real, consented recordings. Pick on WER/CER, latency and cost. Dialect (Egyptian) matters: `ar-SA`
   is Gulf/MSA oriented, so expect a gap on Egyptian speech.
3. Transport: WebRTC or WebSocket from the browser. Needs a TURN/media decision.
4. Behind the existing `voice` feature flag (default off), plus a new flag for streaming mode.
5. AI-created transcripts and scores stay drafts for the user; audio retention follows the existing
   cleanup rules (no raw audio kept).

## Owner / cost decisions (BLOCKED until decided)

- Adding the `pipecat-ai` dependency (license and new runtime footprint; not added here).
- Any hosted service Pipecat would use: a hosted STT/TTS vendor (for example Deepgram, ElevenLabs, Azure
  Speech, Google), Daily or another WebRTC transport, or Pipecat Cloud. Each needs an account, an API key
  entered in the admin credentials, a price check and a data-processing decision (interview audio is
  personal data leaving AWS).
- A budget cap for voice (minutes per user per month) and who approves recorded sample audio for the Arabic
  evaluation.
- If everything stays self-hosted (open-source STT/TTS models), a GPU or CPU sizing decision.

## Consequences

- Swapping the voice vendor is a registered class plus an admin route change, not an edit to interview code.
- Until a second provider is registered, only AWS works. The admin can save a route for another provider,
  and voice calls then fail closed until it is registered.
