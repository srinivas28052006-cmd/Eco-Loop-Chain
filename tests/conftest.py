import os
import sys
import tempfile
from pathlib import Path

os.environ["DISABLE_AI"] = "1"  # tests must pass with no Groq key / no model downloads
os.environ.setdefault("DATABASE_URL", f"sqlite:///{Path(tempfile.gettempdir()) / 'ecoloop_import.db'}")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path):
    from app.main import create_app
    app = create_app(f"sqlite:///{tmp_path / 'test.db'}")
    with TestClient(app) as c:
        c.app_ref = app
        yield c


@pytest.fixture()
def wf(client):
    return client.app_ref.state.wf


def first_viable(plans):
    return next(p for p in plans if p["viable"])
