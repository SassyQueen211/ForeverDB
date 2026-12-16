#!/usr/bin/env python3
"""Local preview server for site/ that tells browsers not to cache, so edits show up on reload.

    python tools/serve.py          # http://localhost:8765
    python tools/serve.py 9000
"""
import functools
import http.server
import os
import sys

SITE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site")


class NoCacheHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache, must-revalidate")
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    handler = functools.partial(NoCacheHandler, directory=SITE)
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"Serving {SITE} at http://localhost:{port}  (Ctrl+C to stop)")
        httpd.serve_forever()
