"""Tiny stand-in for the Gemini API so the app can be tested offline."""
import hashlib
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def vector(text: str, dim: int) -> list[float]:
    v = [0.0] * dim
    for word in re.findall(r"\w+", text.lower()):
        v[int(hashlib.md5(word.encode()).hexdigest(), 16) % dim] += 1
    return v


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        if "batchEmbedContents" in self.path:
            data = {"embeddings": [{"values": vector(r["content"]["parts"][0]["text"], r["outputDimensionality"])}
                                   for r in body["requests"]]}
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())
            return
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for piece in ["This is a **test answer** from the fake model, ", "based on your document [1]."]:
            event = {"candidates": [{"content": {"parts": [{"text": piece}]}}]}
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())


def serve(port: int = 0) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    serve(8765).serve_forever()
