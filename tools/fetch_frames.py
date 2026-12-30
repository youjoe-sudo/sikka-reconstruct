#!/usr/bin/env python3
"""Download one session's frames from the private Supabase bucket."""
import json
import os
import sys
import urllib.error
import urllib.request

URL = os.environ['SUPABASE_URL'].rstrip('/')
KEY = os.environ['SUPABASE_SERVICE_KEY']
BUCKET = os.environ.get('BUCKET', 'sikka-sessions')
EXTS = ('.jpg', '.jpeg', '.png', '.webp')


def api(path, data=None, method='POST'):
    req = urllib.request.Request(
        f'{URL}/storage/v1/{path}',
        data=data,
        method=method,
        headers={
            'apikey': KEY,
            'authorization': f'Bearer {KEY}',
            'content-type': 'application/json',
        },
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def main():
    if len(sys.argv) < 3:
        sys.exit('usage: fetch_frames.py <session_id> <out_dir>')
    session, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)

    body = json.dumps({'prefix': session + '/', 'limit': 1000, 'sortBy': {'column': 'name', 'order': 'asc'}}).encode()
    items = json.loads(api(f'object/list/{BUCKET}', body))
    names = [i['name'] for i in items if i.get('name', '').lower().endswith(EXTS)]
    if not names:
        sys.exit(f'no frames found under {session}/ in {BUCKET}')

    for n in names:
        data = api(f'object/{BUCKET}/{session}/{n}', method='GET')
        with open(os.path.join(out, n), 'wb') as f:
            f.write(data)
    print(f'downloaded {len(names)} frames for session {session}')


if __name__ == '__main__':
    main()
