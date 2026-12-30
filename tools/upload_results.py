#!/usr/bin/env python3
"""Put the reconstruction back into the session's folder in Supabase storage."""
import os
import sys
import urllib.request

URL = os.environ['SUPABASE_URL'].rstrip('/')
KEY = os.environ['SUPABASE_KEY']
BUCKET = os.environ.get('BUCKET', 'sikka-sessions')


def put(path, data, ctype='application/octet-stream'):
    req = urllib.request.Request(
        f'{URL}/storage/v1/object/{BUCKET}/{path}',
        data=data,
        method='POST',
        headers={
            'apikey': KEY,
            'authorization': f'Bearer {KEY}',
            'content-type': ctype,
            'x-upsert': 'true',
        },
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        print(path, r.status)


def main():
    if len(sys.argv) < 3:
        sys.exit('usage: upload_results.py <session_id> <out_dir>')
    session, out = sys.argv[1], sys.argv[2]
    sent = 0
    for root, _, files in os.walk(out):
        for f in files:
            full = os.path.join(root, f)
            rel = os.path.relpath(full, out).replace(os.sep, '/')
            with open(full, 'rb') as fh:
                try:
                    put(f'{session}/recon/{rel}', fh.read())
                    sent += 1
                except Exception as exc:  # keep going, report at the end
                    print('FAILED', rel, exc)
    print(f'uploaded {sent} result files under {session}/recon/')


if __name__ == '__main__':
    main()
