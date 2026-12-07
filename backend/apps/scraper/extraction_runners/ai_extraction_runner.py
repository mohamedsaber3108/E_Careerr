#!/usr/bin/env python3
"""Tier-4 AI extraction runner (ScrapeGraphAI). Standalone, no Django imports.

Job: given ONE vacancy page that the parent already fetched (robots, rate limit and SSRF guard applied there),
find that vacancy's apply link. It makes NO network request of its own: the parent sends the page text and links
and ScrapeGraphAI works on that text only. Model calls go to the parent through ai_runner_common.Broker, which
answers them through the one AI gateway.

Request:  {"url", "title", "company", "page_text", "links": [{"href", "text"}]}
Result:   {"apply_url": str | None, "evidence": {...}}

Setup: see requirements-ai.txt and Dockerfile.ai-extraction in this directory. Run the container with
`--network none`: the runner needs no network at all.
"""
import html
import sys

from ai_runner_common import SYSTEM_PROMPT, Broker, parse_apply_url, serve

MAX_LINKS = 300


def build_document(request: dict) -> str:
    """A small HTML document of the vacancy page (text and links only, no scripts or styles)."""
    links = []
    for link in (request.get("links") or [])[:MAX_LINKS]:
        if isinstance(link, dict) and link.get("href"):
            links.append(f'<a href="{html.escape(str(link["href"]), quote=True)}">'
                         f'{html.escape(str(link.get("text", ""))[:120])}</a>')
    return ("<html><body><h1>" + html.escape(str(request.get("title", ""))) + "</h1><p>"
            + html.escape(str(request.get("page_text", ""))[:20_000]) + "</p>" + "\n".join(links) + "</body></html>")


def build_question(request: dict) -> str:
    return (f"Vacancy: {request.get('title', '')!r} at {request.get('company', '')!r}. "
            "Find the link a candidate uses to apply for THIS vacancy. Answer with JSON only.")


def _scrapegraph_extract(document: str, question: str, broker: Broker):
    """ScrapeGraphAI SmartScraperGraph with a chat model that forwards every call to the parent process."""
    try:
        from langchain_core.language_models.chat_models import BaseChatModel
        from langchain_core.messages import AIMessage
        from langchain_core.outputs import ChatGeneration, ChatResult
        from scrapegraphai.graphs import SmartScraperGraph
    except ImportError as exc:
        raise RuntimeError(f"scrapegraphai is not installed: {exc}") from exc

    class BrokeredChat(BaseChatModel):
        @property
        def _llm_type(self) -> str:
            return "brokered-gateway"

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            prompt = "\n".join(str(getattr(m, "content", m)) for m in messages)
            text = broker.llm(SYSTEM_PROMPT, prompt)
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])

    graph = SmartScraperGraph(
        prompt=question, source=document,  # raw HTML string: ScrapeGraphAI does not fetch anything
        config={"llm": {"model_instance": BrokeredChat(), "model_tokens": 16_000}, "verbose": False},
    )
    return graph.run()


def run(request: dict, broker: Broker, extractor=_scrapegraph_extract) -> dict:
    """`extractor` is injectable so tests run without ScrapeGraphAI."""
    answer = extractor(build_document(request), build_question(request), broker)
    return {"apply_url": parse_apply_url(answer), "evidence": {"engine": "scrapegraphai"}}


if __name__ == "__main__":
    sys.exit(serve(run))
