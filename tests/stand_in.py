"""A stand-in for Money Lover's web service, on this computer only."""

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

EMAIL, PASSWORD, TOKEN = "me@example.com", "right-password", "stand-in-token"

WALLETS = [
    {"_id": "w1", "name": "Cash"},
    {"_id": "w2", "name": "Bank"},
    {"_id": "w3", "name": "Old", "archived": True},
]
CATEGORIES = [
    {"_id": "food", "name": "Food & Beverage", "type": 2},
    {"_id": "stream", "name": "Streaming Service", "type": 2},
    {"_id": "mine", "name": "ചായ Tea", "type": 2},
    {"_id": "out", "name": "Other", "type": 2},
    {"_id": "in", "name": "Other", "type": 1},
    {"_id": "pay", "name": "Salary", "type": 1},
]


class StandIn:
    def __init__(self):
        self.saved = []  # transactions, as the list request returns them
        self.adds = []  # bodies of the add requests, as received
        self.fail_add_number = None  # answer this add with an error, after saving it
        self.lose_adds = False  # say yes to an add, and save nothing
        self.down = False

    def put(self, wallet, category, amount, day, note=""):
        found = next(c for c in CATEGORIES if c["_id"] == category)
        self.saved.append(
            {
                "_id": f"t{len(self.saved)}",
                "account": {"_id": wallet},
                "category": found,
                "amount": float(amount),
                "note": note,
                "displayDate": day if "T" in day else f"{day}T00:00:00.000Z",
            }
        )

    def answer(self, path, headers, body):
        if self.down:
            return 200, "<html>Oops! Something went wrong</html>"
        if path == "/api/user/login-url":
            url = "https://oauth.example/login?client=client-1&token=req"
            return 200, {"error": 0, "data": {"request_token": "req", "login_url": url}}
        if path == "/token":
            assert headers["Authorization"] == "Bearer req"
            assert headers["Client"] == "client-1"
            if json.loads(body) == {"email": EMAIL, "password": PASSWORD}:
                return 200, {"status": True, "access_token": TOKEN}
            return 200, {"status": False, "message": "wrong"}
        if headers["Authorization"] != f"AuthJWT {TOKEN}":
            return 200, {"error": 1, "msg": "user_unauthenticated"}
        if path == "/api/wallet/list":
            return 200, {"error": 0, "data": WALLETS}
        if path == "/api/category/list":
            assert parse_qs(body)["walletId"][0] in {"w1", "w2"}
            return 200, {"error": 0, "data": CATEGORIES}
        if path == "/api/transaction/list":
            ask = json.loads(body)
            found = [
                t
                for t in self.saved
                if t["account"]["_id"] == ask["walletId"]
                and ask["startDate"] <= t["displayDate"][:10] <= ask["endDate"]
            ]
            return 200, {"error": 0, "data": {"daterange": {}, "transactions": found}}
        if path == "/api/transaction/add":
            new = json.loads(body)
            self.adds.append(new)
            if not self.lose_adds:
                self.put(
                    new["account"], new["category"], new["amount"], new["displayDate"], new["note"]
                )
            if len(self.adds) == self.fail_add_number:
                return 502, "bad gateway"
            return 200, {"error": 0, "data": {}}
        return 404, "not found"


@contextmanager
def running():
    site = StandIn()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
            code, answer = site.answer(self.path, self.headers, body)
            data = (answer if isinstance(answer, str) else json.dumps(answer)).encode()
            self.send_response(code)
            if code == 302:
                self.send_header("Location", f"{site.url}/elsewhere")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    site.url = f"http://127.0.0.1:{server.server_port}"
    try:
        yield site
    finally:
        server.shutdown()
        server.server_close()
