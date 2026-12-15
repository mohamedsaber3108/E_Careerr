# Repo shortlist (verified Nov to Dec 2026 from each GitHub page)

Verdicts: ADOPT (spec 12 or 11 adds it, behind a flag), REFERENCE (learn the pattern, write our own), REJECT.

| Repo | Stars | Licence | Verdict | Where | Notes |
|---|---|---|---|---|---|
| D4Vinci/Scrapling | 100.8k | BSD-3 | ADOPT | scraper runner (out of process) | make it the default tier 1 and 2 runner |
| unclecode/crawl4ai | 84.6k | Apache-2.0 | ADOPT | tier 4 runner (out of process) | v0.9.4; pin; audit any LiteLLM pull-in |
| ekzhu/datasketch | 3.0k | MIT | ADOPT | scraper/pipeline/deduplicator.py | MinHash LSH with Redis storage replaces pairwise compare |
| moj-analytical-services/splink | 2.6k | MIT | ADOPT | company identity | Postgres backend; batch job, admin review queue |
| FlagOpen/FlagEmbedding | 12.2k | MIT | ADOPT | vectors/, search/ | BGE-M3 embeddings + bge-reranker-v2-m3; current model all-MiniLM-L6-v2 is English only |
| CAMeL-Lab/camel_tools | 590 | MIT | ADOPT | intelligence/pii_names.py, search normalisation, dialect id | Arabic NER, morphology, dialect identification |
| microsoft/presidio | 12.2k | MIT | ADOPT | gateway no-PII step | English names, phones, addresses |
| redis/redis-vl-python | 427 | MIT | ADOPT | gateway | SemanticCache + SemanticRouter on existing Redis |
| lm-sys/RouteLLM | 5.7k | Apache-2.0 | ADOPT (measured) | gateway "auto" route | claims up to 85% cost cut; must pass our eval set first |
| langfuse/langfuse | 36.1k | MIT except ee/ | ADOPT as separate service | docker service | tracing, prompt versions, evals; metadata only under no-PII mode |
| promptfoo/promptfoo | 26.5k | MIT | ADOPT in CI only | .github/workflows | now part of OpenAI; test tool only, no production data |
| SYSTRAN/faster-whisper | 26.2k | MIT | ADOPT | gateway/voice.py STT provider | out of process |
| pipecat-ai/pipecat | 17.8k | BSD-2 | ADOPT | realtime voice interview | already planned in decision 0004 |
| AudarAI/Audar-TTS-V1 (Flash) | 22 | code Apache-2.0; Flash weights Open v1.0 (commercial) | EVALUATE then ADOPT | gateway/voice.py TTS provider | Egyptian dialect, expression tags; quality and safety eval first |
| rive-app/rive-react | 1.2k | MIT runtime | ADOPT | Rashid 2D character | editor is a paid SaaS |
| met4citizen/TalkingHead | 1.7k | MIT | ADOPT (optional 3D) | Rashid 3D on chat and interview pages | moods built in; Arabic lip-sync via TTS timings or Rhubarb |
| DanielSWolf/rhubarb-lip-sync | 2.8k | check repo | ADOPT (tooling) | offline viseme generation | phonetic recogniser is language independent |
| CopilotKit/CopilotKit | 38.3k | MIT | ADOPT | Rashid in-page context and actions | human-in-the-loop; works with PydanticAI |
| wxt-dev/wxt | 10.8k | MIT | ADOPT | browser-extension/ | one codebase for every browser, MV2 and MV3 |
| rendercv/rendercv | 17.9k | MIT | ADOPT | resume export (extra templates) | Typst; keep existing export |
| nestauk/ojd_daps_skills | 162 | MIT | ADOPT | skills extraction on scraped jobs | maps to ESCO |
| louislam/uptime-kuma | 95.2k | MIT | ADOPT as separate service | ops | status page; 90+ alert channels |
| srbhr/Resume-Matcher | 28.9k | Apache-2.0 | REFERENCE | | tailoring UX |
| AmruthPillai/Reactive-Resume | 46.3k | MIT | REFERENCE | | template design; no RTL |
| speedyapply/JobSpy | 4.6k | MIT | KEEP (discovery only) | | Bayt/Naukri discovery then employer resolution |
| pixiv/three-vrm | 2.2k | MIT | REFERENCE | | VRM alternative |
| livekit/agents | 15.6k | Apache-2.0 | REFERENCE | | alternative to Pipecat; pick one |
| kamranahmedse/driver.js | 27.0k | MIT | REFERENCE | | highlight engine if simpler than our tour |
| rrweb-io/rrweb | 20.3k | MIT | REFERENCE | | only with explicit consent; decision 0007 |
| protectai/llm-guard | 3.2k | MIT | REJECT | | archived |
| mem0, graphiti | 68.1k, 32.5k | Apache-2.0 | REJECT | | duplicates Rashid memory; graph DB |
| novuhq/novu | 40.3k | MIT core | REJECT | | duplicates Email Center |
| Ready Player Me | | | REJECT | | service shut down 31 Jan 2026 |
| Firecrawl, LiteLLM, auto-apply bots | | | REJECT | | AGPL; supply chain; ethics |
