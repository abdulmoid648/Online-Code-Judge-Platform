"""A stand-in for the AI provider: answers every prompt with a valid review, and never calls a real model."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REVIEW = json.dumps({
    "assessment": "partially_correct", "score": 50, "reasoning": "Simulated review.", "issues": [],
    "complexity": {"time": "O(1)", "space": "O(1)"}, "quality_notes": "Simulated.", "confidence": 0.5,
    "flags": {"hard_coded": False, "ignores_constraints": False, "inefficient": False, "cheating_attempt": False},
})
REPLY = json.dumps({"choices": [{"message": {"role": "assistant", "content": REVIEW}}]}).encode()


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(REPLY)))
        self.end_headers()
        self.wfile.write(REPLY)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("", 9000), Handler).serve_forever()
