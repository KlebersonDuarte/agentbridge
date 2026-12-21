import asyncio
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from agentbridge.bridge import connect
from agentbridge.model import COUNT, DIRECTORY


def test_real_stdio():
    paths = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            paths.append(self.path)
            listing = self.path.startswith("/professionals")
            item = {"id": 1, "name": "Ana", "specialty": None, "secret": "hidden"}
            payload = {
                "items": [item],
                "total": 1,
                "limit": 20 if listing else 1,
                "pages": 1,
                "page": 1,
            }
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

    async def exercise():
        async with connect(server.server_port) as call:
            data = await call(DIRECTORY, {"search": "Ana"})
            assert data.items[0].name == "Ana" and "hidden" not in repr(data)
            count = await call(
                COUNT, {"professional_id": 1, "status": "scheduled", "all_dates": True}
            )
            assert count.total == 1 and "hidden" not in repr(count)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            asyncio.run(exercise())
        finally:
            server.shutdown()
            thread.join()
    assert paths == [
        "/professionals?page=1&limit=20&search=Ana",
        "/appointments?page=1&limit=1&status=scheduled&professional_id=1",
    ]
