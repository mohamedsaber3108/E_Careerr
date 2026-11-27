"""
T-CPU-01: every code path that uses torch still imports and runs on CPU.

The backend pins the CPU builds of torch (requirements.txt). These tests prove
the ML stack works with no GPU and no nvidia/triton packages.

- Import tests run when torch is installed (the full requirements); else skip.
- Run tests load real models (downloaded on first use), so they run only with
  RUN_ML_SMOKE=1, for the deploy check on a new venv (RUNBOOK-T-CPU-01).
"""
import importlib
import importlib.metadata as md
import os
from unittest.mock import patch

import pytest

torch = pytest.importorskip("torch")

run_ml = pytest.mark.skipif(
    os.environ.get("RUN_ML_SMOKE") != "1",
    reason="set RUN_ML_SMOKE=1 to load real models (downloads on first run)",
)


def test_torch_is_cpu_build():
    assert not torch.cuda.is_available()
    assert torch.version.cuda is None, "torch is a CUDA build; use the CPU wheel"


def test_no_gpu_packages_installed():
    names = {(d.metadata["Name"] or "").lower() for d in md.distributions()}
    gpu = sorted(n for n in names if n.startswith("nvidia-") or n == "triton")
    assert gpu == [], f"GPU packages installed: {gpu}"


@pytest.mark.parametrize("module", [
    "docling.document_converter",   # apps/profiles/cv_parser.py, apps/intelligence/document_processor.py
    "easyocr",                      # apps/profiles/cv_parser.py
    "sentence_transformers",        # apps/skills/esco_embeddings.py
    "bertopic",                     # apps/intelligence/trend_detection.py
    "torchvision",
])
def test_ml_module_imports(module):
    top = module.split(".")[0]
    dist = {"sentence_transformers": "sentence-transformers"}.get(top, top)
    try:
        md.version(dist)
    except md.PackageNotFoundError:
        # e.g. bertopic needs hdbscan, which has no wheel for every platform.
        pytest.skip(f"{dist} not installed in this venv")
    importlib.import_module(module)


def _small_pdf(path):
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path))
    c.drawString(72, 720, "Jane Doe - Python developer 2019 - 2023")
    c.save()


def _small_png(path):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (480, 80), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=36)
    except TypeError:  # older Pillow
        font = ImageFont.load_default()
    draw.text((10, 20), "PYTHON DEVELOPER", fill="black", font=font)
    img.save(path)


def _no_fallback(*args, **kwargs):
    raise AssertionError("fell back to pdfplumber: the ML path failed on CPU")


@run_ml
def test_cv_parser_docling_runs_on_cpu(tmp_path):
    from apps.profiles.cv_parser import DoclingParserPlugin

    pdf = tmp_path / "cv.pdf"
    _small_pdf(pdf)
    plugin = DoclingParserPlugin()
    with patch.object(plugin, "_fallback_to_pdfplumber", _no_fallback):
        text = plugin.extract_text(str(pdf))
    assert "Python developer" in text


@run_ml
def test_document_processor_docling_runs_on_cpu(tmp_path):
    from apps.intelligence.document_processor import DocumentProcessor

    pdf = tmp_path / "doc.pdf"
    _small_pdf(pdf)
    proc = DocumentProcessor()
    assert proc.converter != "fallback"
    with patch.object(proc, "_extract_pdf_fallback", _no_fallback):
        result = proc.extract_text(pdf)
    assert "Python developer" in result.text


@run_ml
def test_cv_parser_easyocr_runs_on_cpu(tmp_path):
    from apps.profiles.cv_parser import EasyOCRParserPlugin

    png = tmp_path / "cv.png"
    _small_png(png)
    with patch("apps.profiles.cv_parser.logger") as log:
        text = EasyOCRParserPlugin().extract_text(str(png))
    log.error.assert_not_called()
    assert "PYTHON" in text.upper()


@run_ml
def test_esco_embedding_model_runs_on_cpu():
    from apps.skills.esco_embeddings import ESCOEmbeddingMatcher

    matcher = ESCOEmbeddingMatcher()
    assert matcher.model is not None
    vec = matcher.model.encode("Python programming")
    assert len(vec) > 0
    assert str(matcher.model.device) == "cpu"


@run_ml
def test_bertopic_builds_on_cpu():
    BERTopic = pytest.importorskip("bertopic").BERTopic

    BERTopic(language="multilingual", min_topic_size=10, nr_topics="auto", verbose=False)
