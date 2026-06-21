import json
import os
import mimetypes
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import db

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def _serve_static(self, path):
        if path == "/" or path == "":
            path = "/index.html"
        filepath = os.path.join(STATIC_DIR, path.lstrip("/"))
        if not os.path.isfile(filepath):
            self.send_response(404)
            self.end_headers()
            return
        ctype = mimetypes.guess_type(filepath)[0] or "application/octet-stream"
        with open(filepath, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = parse_qs(parsed.query)

        if path.startswith("/api/"):
            self._handle_api_get(path, qs)
        else:
            self._serve_static(path)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path.startswith("/api/"):
            body = self._read_body()
            self._handle_api_post(path, body)
        else:
            self.send_response(404)
            self.end_headers()

    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path.startswith("/api/"):
            body = self._read_body()
            self._handle_api_put(path, body)
        else:
            self.send_response(404)
            self.end_headers()

    def _handle_api_get(self, path, qs):
        if path == "/api/players":
            self._send_json(db.list_players())
        elif path == "/api/levels":
            self._send_json(db.list_levels())
        elif path == "/api/prizes":
            self._send_json(db.list_prizes())
        elif path.startswith("/api/players/"):
            parts = path.split("/")
            pid = int(parts[3])
            sub = parts[4] if len(parts) > 4 else None
            if sub == "history":
                self._send_json(db.player_challenge_history(pid))
            elif sub == "redemptions":
                self._send_json(db.list_redemptions(pid))
            elif sub is None:
                p = db.get_player(pid)
                if p:
                    self._send_json(p)
                else:
                    self._send_json({"error": "玩家不存在"}, 404)
            else:
                self._send_json({"error": "未找到"}, 404)
        elif path == "/api/stats/monthly":
            self._send_json(db.monthly_stats())
        elif path == "/api/redemptions":
            self._send_json(db.list_redemptions())
        else:
            self._send_json({"error": "未找到"}, 404)

    def _handle_api_post(self, path, body):
        try:
            if path == "/api/players":
                pid = db.create_player(body["nickname"], body["phone"])
                self._send_json({"id": pid}, 201)
            elif path == "/api/levels":
                lid = db.create_level(
                    body["name"], body["difficulty"], body["base_points"], body.get("status", "开放")
                )
                self._send_json({"id": lid}, 201)
            elif path == "/api/challenges":
                result, err = db.create_challenge(
                    body["player_id"], body["level_id"], body["time_seconds"], body["passed"]
                )
                if err:
                    self._send_json({"error": err}, 400)
                else:
                    self._send_json(result, 201)
            elif path == "/api/prizes":
                pid = db.create_prize(body["name"], body["points_cost"])
                self._send_json({"id": pid}, 201)
            elif path == "/api/redemptions":
                result, err = db.redeem_prize(body["player_id"], body["prize_id"])
                if err:
                    self._send_json({"error": err}, 400)
                else:
                    self._send_json(result, 201)
            else:
                self._send_json({"error": "未找到"}, 404)
        except KeyError as e:
            self._send_json({"error": f"缺少参数: {e}"}, 400)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _handle_api_put(self, path, body):
        if path.startswith("/api/levels/"):
            lid = int(path.split("/")[3])
            try:
                db.update_level(lid, **body)
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
        else:
            self._send_json({"error": "未找到"}, 404)


def main():
    db.init_db()
    server = HTTPServer(("127.0.0.1", 5938), Handler)
    print("服务已启动: http://localhost:5938")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
