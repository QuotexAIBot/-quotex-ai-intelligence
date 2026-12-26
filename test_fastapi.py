import pytest

pytest.importorskip("fastapi")


def test_fastapi_app_registers_every_route(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    from qai.main import app
    from qai.service import ROUTES
    schema = app.openapi()["paths"]
    for method, path, *_ in ROUTES:
        assert method.lower() in schema[path]
