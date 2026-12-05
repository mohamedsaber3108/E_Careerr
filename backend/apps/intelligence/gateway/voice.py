"""
Voice clients for the gateway (spec 01b task 5). Speech to text and text to speech use AWS (Transcribe, Polly,
and S3 for the audio hand-off) with the server's own AWS access. Another voice provider is spec 09 work;
the voice routes can be saved in the admin now but only AWS is wired.
"""
from __future__ import annotations

import boto3
from django.conf import settings

from . import usage
from .providers import ResolvedRoute


def aws_voice_clients():
    """(polly, transcribe, s3) clients. The only place that builds them."""
    region = getattr(settings, "AWS_REGION", "us-east-1")
    return (boto3.client("polly", region_name=region), boto3.client("transcribe", region_name=region),
            boto3.client("s3", region_name=region))


def record_voice(task: str, *, ok: bool, user_id: int | None = None, error: str = "") -> None:
    """Count one voice call (no audio, no text). Cost stays 0: AWS bills it, not the gateway."""
    route = ResolvedRoute(provider="aws", model_id="polly" if task == "voice_tts" else "transcribe", source="env",
                          task=task)
    resp = None if not ok else type("R", (), {"tokens_in": 0, "tokens_out": 0, "cost_usd": 0, "latency_ms": 0})()
    usage.record(route=route, task=task, feature="voice", user_id=user_id, response=resp,
                 error="" if ok else (error or "VoiceError"))
