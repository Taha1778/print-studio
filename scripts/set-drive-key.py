#!/usr/bin/env python3
"""Store a service-account JSON in .env without printing its contents."""
import argparse
import base64
import json
import os
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('key_file', type=Path, help='Downloaded Google service-account JSON')
parser.add_argument('--env', type=Path, default=Path('.env'), help='Destination environment file')
args = parser.parse_args()
try:
    key = json.loads(args.key_file.read_text())
    if key.get('type') != 'service_account' or not key.get('private_key') or not key.get('client_email'):
        raise ValueError()
except (OSError, ValueError, AttributeError):
    raise SystemExit('The input is not a readable service-account JSON key.') from None
value = base64.b64encode(json.dumps(key, separators=(',', ':')).encode()).decode()
lines = args.env.read_text().splitlines() if args.env.exists() else []
lines = [line for line in lines if not line.startswith(('STUDIO_DRIVE_SERVICE_ACCOUNT_B64=', 'STUDIO_DRIVE_CREDENTIALS='))]
lines.append('STUDIO_DRIVE_SERVICE_ACCOUNT_B64=' + value)
fd = os.open(args.env, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, 'w') as destination:
    os.fchmod(destination.fileno(), 0o600)
    destination.write('\n'.join(lines) + '\n')
print('Drive credential saved in .env; no key printed. Remove the downloaded JSON after verification.')
