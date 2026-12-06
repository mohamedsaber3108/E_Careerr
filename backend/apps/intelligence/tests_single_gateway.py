"""
Spec 01b task 6: one gateway. The build fails when any module outside apps/intelligence/gateway/
- creates an AI SDK client (Bedrock, Polly, Transcribe, Anthropic, OpenAI, Google, Cohere, pydantic-ai models),
- reads an AI key from settings or the environment,
- or imports the legacy Bedrock client or plugin.

ALLOWED lists the only exceptions and says why. A new exception needs a review, so it must be added here.
"""
import re
from pathlib import Path

APPS = Path(__file__).resolve().parents[1]
GATEWAY = APPS / "intelligence" / "gateway"

# file (relative to apps/) -> reason
ALLOWED = {
    "intelligence/bedrock_client.py": "the Bedrock client factory and health probe; used only by the gateway and the health views",
    "intelligence/bedrock_plugin.py": "the legacy Bedrock text plugin; used only by gateway/providers.py",
}

CREATE_CLIENT = [
    r"boto3\.(client|resource)\(\s*['\"](bedrock[a-z\-]*|polly|transcribe|comprehend|textract)['\"]",
    r"\banthropic\.(Async)?Anthropic\(",
    r"\b(Async)?OpenAI\(",
    r"\bgenai\.(Client|GenerativeModel|configure)\b",
    r"\bcohere\.(Async)?Client\(",
    r"\bBedrockProvider\(",
    r"\bBedrockConverseModel\(",
    r"\b(OpenAIChatModel|OpenAIModel|AnthropicModel|GoogleModel|GeminiModel)\(",
    # a Bedrock runtime client from any boto3 session, not only boto3.client(...)
    r"\.client\(\s*(service_name\s*=\s*)?['\"]bedrock(-agent)?-runtime['\"]",
    # third-party LLM wrappers (litellm/crawl4ai style "bedrock/<model>") call the provider themselves
    r"provider\s*=\s*f?['\"](bedrock|anthropic|openai|gemini|groq)/",
    r"\bLLMExtractionStrategy\(",
]
READ_KEY = [
    r"settings\.(ANTHROPIC|OPENAI|GOOGLE_API|GEMINI|COHERE|OPENROUTER|TOGETHER)[A-Z_]*",
    r"getattr\(\s*settings,\s*['\"](ANTHROPIC|OPENAI|GOOGLE_API|GEMINI|COHERE|OPENROUTER|TOGETHER)[A-Z_]*['\"]",
    r"os\.(environ\.get|getenv)\(\s*['\"](ANTHROPIC|OPENAI|GOOGLE_API|GEMINI|COHERE|OPENROUTER|TOGETHER)[A-Z_]*['\"]",
    r"os\.environ\[\s*['\"](ANTHROPIC|OPENAI|GOOGLE_API|GEMINI|COHERE|OPENROUTER|TOGETHER)[A-Z_]*['\"]",
    r"(settings\.|getattr\(\s*settings,\s*['\"])AWS_(ACCESS_KEY_ID|SECRET_ACCESS_KEY|SESSION_TOKEN)",
    r"os\.(environ\.get|getenv)\(\s*['\"]AWS_(ACCESS_KEY_ID|SECRET_ACCESS_KEY|SESSION_TOKEN)['\"]",
    r"os\.environ\[\s*['\"]AWS_(ACCESS_KEY_ID|SECRET_ACCESS_KEY|SESSION_TOKEN)['\"]",
    # any env read whose name says it is an AI key, e.g. MISTRAL_API_KEY, GROQ_API_KEY
    r"os\.(environ\.get|getenv)\(\s*['\"]([A-Z0-9]+_)*(LLM|AI|GPT|CLAUDE|MISTRAL|GROQ|DEEPSEEK)(_[A-Z0-9]+)*_API_KEY['\"]",
]
LEGACY_IMPORT = [
    r"\bget_runtime_client\b",
    r"\bget_control_client\b",
    r"\bBedrockLLMPlugin\b",
]


def _source_files():
    for path in APPS.rglob("*.py"):
        rel = path.relative_to(APPS).as_posix()
        name = path.name
        if (
            "/migrations/" in f"/{rel}" or "/tests/" in f"/{rel}" or name.startswith(("tests_", "test_", "conftest"))
            or name == "tests.py" or GATEWAY in path.parents
        ):
            continue
        yield rel, path


def _code_lines(path: Path):
    """Lines of code without comments and without docstring text (enough for these patterns)."""
    in_doc = False
    for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
        stripped = line.strip()
        if stripped.count('"""') % 2 == 1 or stripped.count("'''") % 2 == 1:
            in_doc = not in_doc
            continue
        if in_doc or stripped.startswith("#"):
            continue
        yield n, line.split("  # ")[0]


def _scan(patterns):
    hits = []
    compiled = [re.compile(p) for p in patterns]
    for rel, path in _source_files():
        if rel in ALLOWED:
            continue
        for n, line in _code_lines(path):
            if any(c.search(line) for c in compiled):
                hits.append(f"{rel}:{n}: {line.strip()[:100]}")
    return hits


def test_no_ai_sdk_client_outside_the_gateway():
    assert not _scan(CREATE_CLIENT), "AI SDK clients must be built inside apps/intelligence/gateway/:\n" + "\n".join(_scan(CREATE_CLIENT))


def test_no_ai_key_is_read_outside_the_gateway():
    assert not _scan(READ_KEY), "AI keys must be read only by the gateway:\n" + "\n".join(_scan(READ_KEY))


def test_nothing_imports_the_legacy_bedrock_client_or_plugin():
    hits = _scan(LEGACY_IMPORT)
    assert not hits, "Use apps.intelligence.gateway, not the Bedrock client or plugin:\n" + "\n".join(hits)


def test_the_allow_list_is_real_and_small():
    for rel in ALLOWED:
        assert (APPS / rel).exists(), f"{rel} is in ALLOWED but does not exist: remove it"
    assert len(ALLOWED) <= 2


def test_the_scanner_catches_a_violation(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import boto3\nclient = boto3.client('bedrock-runtime')\nkey = settings.OPENAI_API_KEY\n")
    lines = [line for _, line in _code_lines(bad)]
    assert any(re.search(CREATE_CLIENT[0], line) for line in lines)
    assert any(re.search(READ_KEY[0], line) for line in lines)


def test_the_scanner_catches_session_clients_and_env_key_reads(tmp_path):
    bad = tmp_path / "bad2.py"
    env_name = "AWS_" + "SECRET_ACCESS_KEY"  # built here so the test file itself stays clean
    bad.write_text(
        "s = boto3.Session()\nc = s.client('bedrock-runtime')\n"
        "k = os.environ.get('MISTRAL_API_KEY')\n"
        f"a = os.getenv('{env_name}')\n"
    )
    lines = [line for _, line in _code_lines(bad)]
    create = [re.compile(p) for p in CREATE_CLIENT]
    read = [re.compile(p) for p in READ_KEY]
    assert any(p.search(lines[1]) for p in create)
    assert any(p.search(lines[2]) for p in read)
    assert any(p.search(lines[3]) for p in read)
