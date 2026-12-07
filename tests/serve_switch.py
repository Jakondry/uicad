#!/usr/bin/env python3
"""A static server whose folder can be switched while it runs, so that an earlier editor build and the
current one are served from ONE browser origin (browser storage belongs to an origin).

    python3 tests/serve_switch.py 8790 /tmp/uicad-root.txt

The file named last holds the folder to serve; tests rewrite it. Responses are never cached."""
import http.server, pathlib, socketserver, sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8790
ROOT = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else '/tmp/uicad-root.txt')


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        self.directory = ROOT.read_text().strip()
        return super().translate_path(path)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, *a):
        pass


socketserver.ThreadingTCPServer.allow_reuse_address = True
with socketserver.ThreadingTCPServer(('127.0.0.1', PORT), Handler) as s:
    s.serve_forever()
