"""Unit tests for Phase 6C (Model Forge) corpus, recipes, QAT hooks & verify gate."""

from __future__ import annotations

from pathlib import Path

import pytest

from nadia.forge import (
    QatHookSpec,
    build_calibration_corpus,
    build_imatrix_cmd,
    build_qat_hook_command,
    build_quantize_cmd,
    detect_repetition_collapse,
    verify_forged_model,
)


def test_forge_corpus_and_commands(tmp_path: Path) -> None:
    corpus_dir = tmp_path / "corpus"
    corpus_dir.mkdir()
    (corpus_dir / "notes.md").write_text("Hardware-aware edge AI inference.", encoding="utf-8")
    (corpus_dir / "code.py").write_text("def add(a, b): return a + b\n", encoding="utf-8")
    (corpus_dir / "skip.bin").write_bytes(b"\x00\x01")

    out_corpus, count = build_calibration_corpus(corpus_dir, tmp_path / "cal.txt")
    assert count == 2
    assert "Hardware-aware" in out_corpus.read_text(encoding="utf-8")

    im_cmd = build_imatrix_cmd(
        model_path=tmp_path / "base.gguf",
        corpus_file=out_corpus,
        out_path=tmp_path / "im.dat",
        binary="llama-imatrix",
    )
    assert "-m" in im_cmd and "-o" in im_cmd

    q_cmd = build_quantize_cmd(
        model_path=tmp_path / "base.gguf",
        out_path=tmp_path / "out.gguf",
        recipe="iq2_xs_safe",
        imatrix_path=tmp_path / "im.dat",
        binary="llama-quantize",
    )
    assert "--imatrix" in q_cmd
    assert "IQ2_XS" in q_cmd

    with pytest.raises(ValueError, match="Unknown forge recipe"):
        build_quantize_cmd(model_path=tmp_path / "a.gguf", out_path=tmp_path / "b.gguf", recipe="x")

    fake_hook = tmp_path / "run_qat.py"
    fake_hook.write_text("# stub", encoding="utf-8")
    h_cmd = build_qat_hook_command(
        QatHookSpec(name="bitdistiller", executable=str(fake_hook)),
        model_path=tmp_path / "base.gguf",
        out_dir=tmp_path / "qat_out",
    )
    assert str(fake_hook) in h_cmd


def test_forge_verify_repetition_collapse_and_promote(tmp_path: Path) -> None:
    loop_text = " ".join(["the model is the model is"] * 10)
    assert detect_repetition_collapse(loop_text) is True
    good_text = "Memory bandwidth determines token generation speed during CPU-bound decoding."
    assert detect_repetition_collapse(good_text) is False

    gguf = tmp_path / "my-forged-q4.gguf"
    gguf.write_bytes(b"GGUF-stub-data")

    fail = verify_forged_model(gguf, pass_rate=0.90, sample_outputs=[loop_text], promote=True)
    assert fail.passed is False
    assert fail.repetition_collapsed is True
    assert fail.promoted_path is None

    home = tmp_path / "nadia_home"
    ok = verify_forged_model(
        gguf,
        pass_rate=0.85,
        sample_outputs=[good_text],
        min_quality=0.75,
        promote=True,
        nadia_home=home,
    )
    assert ok.passed is True
    assert ok.promoted_path is not None
    assert (home / "models" / gguf.name).is_file()
    assert (home / "custom_models.yaml").is_file()
