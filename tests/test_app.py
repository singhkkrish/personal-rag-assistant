import io
import os
import tempfile
import threading
import time

import pytest

from tests.fake_gemini import serve

server = serve()
threading.Thread(target=server.serve_forever, daemon=True).start()
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ["GEMINI_BASE_URL"] = f"http://127.0.0.1:{server.server_port}"
os.environ["APP_PASSWORD"] = "secret123"
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db")

from docx import Document  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ingest, retrieval  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def wait_ready(client, doc_id):
    for _ in range(100):
        doc = next(d for d in client.get("/api/documents").json() if d["id"] == doc_id)
        if doc["status"] != "processing":
            return doc
        time.sleep(0.1)
    raise AssertionError("indexing timed out")


def test_chunking_keeps_all_words():
    text = " ".join(f"word{i}" for i in range(2000))
    pieces = ingest.split_text(text)
    assert len(pieces) > 1 and all(len(p) <= 1200 for p in pieces)
    assert set(" ".join(pieces).split()) == set(text.split())


def test_rank_fusion_prefers_items_in_both_lists():
    assert retrieval.rrf([[1, 2, 3], [4, 2, 5]])[0] == 2


def test_docx_extraction():
    buffer = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Hello from Word")
    doc.save(buffer)
    assert "Hello from Word" in ingest.extract_text("a.docx", buffer.getvalue())[0][1]


def test_login_required(client):
    assert client.get("/api/documents").status_code == 401
    assert client.post("/api/login", json={"password": "nope"}).status_code == 401
    assert client.post("/api/login", json={"password": "secret123"}).status_code == 200
    assert client.get("/api/documents").status_code == 200


def test_upload_chat_and_cleanup(client):
    files = {"file": ("os_notes.txt", b"A deadlock needs mutual exclusion, hold and wait, "
                                      b"no preemption and circular wait.", "text/plain")}
    res = client.post("/api/documents", files=files)
    assert res.status_code == 202
    doc_id = res.json()["id"]
    assert wait_ready(client, doc_id)["status"] == "ready"
    assert client.post("/api/documents", files=files).status_code == 409

    reply = client.post("/api/chat", json={"message": "What does a deadlock need?"}).text
    assert '"sources"' in reply and "test answer" in reply and '"done"' in reply

    chats = client.get("/api/conversations").json()
    chat_id = chats[0]["id"]
    follow = client.post("/api/chat", json={"message": "explain more", "conversation_id": chat_id}).text
    assert '"done"' in follow
    assert len(client.get(f"/api/conversations/{chat_id}").json()["messages"]) == 4
    assert "os_notes.txt" in client.get(f"/api/conversations/{chat_id}/export").text

    client.delete(f"/api/documents/{doc_id}")
    client.delete(f"/api/conversations/{chat_id}")
    assert client.get("/api/stats").json() == {"documents": 0, "chunks": 0, "conversations": 0}


def test_bad_files_are_rejected(client):
    assert client.post("/api/documents", files={"file": ("x.exe", b"abc")}).status_code == 400
    res = client.post("/api/documents", files={"file": ("broken.pdf", b"not a pdf")})
    assert wait_ready(client, res.json()["id"])["status"] == "failed"
