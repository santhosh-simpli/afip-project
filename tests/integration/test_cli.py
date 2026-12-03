from pathlib import Path

from afip.__main__ import main

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pdfs"
GOOD_ENV = {"ANTHROPIC_API_KEY": "sk-offline-test", "AFIP_MODEL": "fake-model"}


def test_no_arguments_is_a_usage_error_with_exit_1(tmp_path):
    assert main([], environ=GOOD_ENV) == 1


def test_bad_argument_is_exit_1_not_argparse_default_2(tmp_path):
    assert main(["brief", "--nonsense"], environ=GOOD_ENV) == 1


def test_missing_model_exits_1_before_reading_the_pdf_and_writes_nothing(tmp_path):
    env = {"ANTHROPIC_API_KEY": "sk-offline-test"}
    code = main(["brief", str(FIX / "positive_01_acme_10k.pdf"), "--out", str(tmp_path)], environ=env)
    assert code == 1
    assert list(tmp_path.iterdir()) == []


def test_missing_key_exits_1_and_names_it(tmp_path, capsys):
    env = {"AFIP_MODEL": "fake-model"}
    code = main(["brief", str(FIX / "positive_01_acme_10k.pdf"), "--out", str(tmp_path)], environ=env)
    assert code == 1
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


def test_ingestion_error_message_names_the_file_and_no_brief_is_written(tmp_path, capsys):
    for name in ("negative_05_omega_scanned_no_text.pdf", "negative_06_truncated_file.pdf"):
        out = tmp_path / name
        code = main(["brief", str(FIX / name), "--out", str(out)], environ=GOOD_ENV)
        err = capsys.readouterr().err
        assert code == 4
        assert name in err  # BR-001
        assert not (out / "brief.md").exists()
