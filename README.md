# AFIP: verified finance brief (training project)

A command-line tool that reads one text-based PDF filing, asks a model to propose
figures and risk signals, and releases a brief only for figures that code can
find, word for word, on the stated page.

Full requirements: `../brainstorms/2026-11-20-1418-afip-verified-brief-requirements.md`

## Build and run in VS Code

1. **Open the folder.** File > Open Folder > `afip-project`.
2. **Check Python.** Terminal (Ctrl+`):
   ```powershell
   python --version
   ```
   Python 3 is required. Use `python`, not `python3`, on Windows.
3. **Install pytest** (the only third-party package):
   ```powershell
   python -m pip install pytest
   ```
   If PyPI is blocked on this machine, the test command will not run until pytest is installed.
4. **Regenerate the fixtures** (optional, they are already committed):
   ```powershell
   python tools\make_fixtures.py
   ```
5. **Run the offline tests.** No network and no API key are needed:
   ```powershell
   python -m pytest
   ```
   If pytest's temp folder is locked, add `--basetemp=.pytest_tmp`.
6. **Run the tool on a fixture.** Without a key, the tool stops with exit 1 and names the missing variable:
   ```powershell
   python -m afip brief tests\fixtures\pdfs\positive_01_acme_10k.pdf --out out\acme
   ```
7. **Real model run (optional, not part of the offline suite).** Set both variables in your user environment, never in a file, then reopen VS Code:
   ```powershell
   setx ANTHROPIC_API_KEY "<your key>"
   setx AFIP_MODEL "<model name>"
   ```

## Exit codes

| Result | Exit |
|---|---|
| `brief_released` | 0 |
| `escalated_to_analyst` | 2 |
| `no_verified_figures` | 3 |
| `ingestion_error` | 4 |
| `claude_error` | 5 |
| `output_write_failed` | 6 |
| Usage or missing configuration | 1 |

## Layout

- `afip/`: reader, config, Claude client, extractor, validator, quality gate, outputs, audit, pipeline, CLI.
- `tests/unit/`, `tests/integration/`: offline tests.
- `tests/fakes/`: fake Claude client and one hand-written reply per fixture.
- `tests/fixtures/pdfs/`: eight PDFs and `manifest.json`, written by `tools/make_fixtures.py`.
- `conftest.py`: blocks network access in every test.
