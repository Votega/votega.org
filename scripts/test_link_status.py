#!/usr/bin/env python3
"""Invariants of validate_place_meetings.link_status. No internet: a throwaway HTTP
server on 127.0.0.1 answers each path with a chosen status.

Why this exists: on 2026-11-29 the scheduled run quarantined Oglethorpe County with
"all 2 sampled links dead" - but the links were fine. Wix's file host had answered
the GitHub runner with HTTP 429 (Too Many Requests) after the scrape's own downloads,
and link_status read every 4xx as dead. A 429 is a verdict on US, not on the link,
so it must be retried and, if it persists, count as 'unreachable' (which only warns),
never 'dead' (which fails the run).

Run: python scripts/test_link_status.py
"""

import http.server
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(__file__))
import validate_place_meetings as V  # noqa: E402

V.time.sleep = lambda s: None          # no real waiting between retries

HITS = {}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        HITS[self.path] = HITS.get(self.path, 0) + 1
        if self.path == '/ok':
            code = 200
        elif self.path == '/gone':
            code = 404
        elif self.path == '/forbidden':
            code = 403
        elif self.path == '/busy':
            code = 429
        elif self.path == '/busy-then-ok':
            code = 429 if HITS[self.path] == 1 else 200
        else:
            code = 500
        self.send_response(code)
        self.end_headers()

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % srv.server_port

failures = []


def check(cond, msg):
    print('  %s  %s' % ('ok  ' if cond else 'FAIL', msg))
    if not cond:
        failures.append(msg)


print('link_status')
check(V.link_status(BASE + '/ok') == 'alive', '200 -> alive')
check(V.link_status(BASE + '/gone') == 'dead', '404 -> dead')
check(V.link_status(BASE + '/forbidden') == 'dead', '403 -> dead (unchanged)')
st = V.link_status(BASE + '/busy', retries=2)
check(st == 'unreachable', '429 every time -> unreachable, not dead: %r' % st)
check(HITS.get('/busy') == 3, '429 is retried like a 5xx (1 + 2 retries): %r' % HITS.get('/busy'))
check(V.link_status(BASE + '/busy-then-ok') == 'alive', 'a 429 that clears on retry -> alive')
check(V.link_status(BASE + '/error') == 'unreachable', '5xx every time -> unreachable (unchanged)')

srv.shutdown()
if failures:
    print('\n%d check(s) FAILED' % len(failures))
    sys.exit(1)
print('\nAll link_status invariants hold.')
