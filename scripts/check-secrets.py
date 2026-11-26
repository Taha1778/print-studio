#!/usr/bin/env python3
"""Scan the staged Git snapshot without printing matched credential values."""
import re
import subprocess
import sys
from pathlib import Path

paths = subprocess.check_output(['git','diff','--cached','--name-only','--diff-filter=ACMR','-z']).decode().split('\0')
patterns = [
    rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
    rb'gh[pousr]_[A-Za-z0-9]{30,}',
    rb'github_pat_[A-Za-z0-9_]{40,}',
    rb'(?:EA[A-Za-z]|IGAA)[A-Za-z0-9]{70,}',
    rb'AIza[A-Za-z0-9_-]{30,}',
]
known = []
# Compare against local values as an extra check; never emit the values themselves.
for envfile in Path('.').glob('.env*'):
    if envfile.name.endswith('.example') or not envfile.is_file():
        continue
    for line in envfile.read_text().splitlines():
        key, sep, value = line.partition('=')
        value = value.strip().strip("'\"")
        if sep and re.search(r'PASSWORD|SECRET|TOKEN|SERVICE_ACCOUNT',key) and len(value)>=12:
            known.append(value.encode())
failures=[]
for name in filter(None,paths):
    path=Path(name)
    if ((any(part in {'data','agy-home','secrets','.venv','.impeccable','pending-messaging'} for part in path.parts))
        or (path.name.startswith('.env') and path.name!='.env.example')
        or re.search(r'\.(?:sqlite3?|db|xlsx|pem|key)(?:-|$)',path.name)):
        failures.append((name,'private/runtime file'))
        continue
    content=subprocess.check_output(['git','show',':'+name])
    if any(re.search(pattern,content) for pattern in patterns) or any(value in content for value in known):
        failures.append((name,'possible credential'))
for name,reason in failures:
    print(f'REJECTED {name}: {reason}')
if failures:
    sys.exit(1)
print(f'Staged secret scan passed ({len(list(filter(None,paths)))} files). No matched values printed.')
