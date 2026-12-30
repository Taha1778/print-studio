#!/usr/bin/env python3
"""Measure what matching processes cost while idle (Linux, read-only).

    sudo python3 measure_idle.py 'studio/server.py|studio/shop_api.py' 70

Use a window longer than the slowest periodic job. "write" is what the kernel
counted as dirtied by the process; short-lived files may never reach the disk.
"""
import os
import re
import sys
import time

SKIP = re.compile(r'^(sudo|bash|sh|ssh|/sbin/docker-init) |measure_idle\.py')


def sample(pid):
    with open(f'/proc/{pid}/io') as file:
        io = dict(line.split(': ') for line in file.read().splitlines())
    with open(f'/proc/{pid}/stat') as file:
        stat = file.read().rsplit(')', 1)[1].split()
    ticks = (int(stat[11]) + int(stat[12])) / os.sysconf('SC_CLK_TCK')
    return ticks, int(io['read_bytes']), int(io['write_bytes']), int(io['syscr']) + int(io['syscw'])


def matching(pattern):
    found = {}
    for pid in filter(str.isdigit, os.listdir('/proc')):
        try:
            with open(f'/proc/{pid}/cmdline') as file:
                command = file.read().replace('\0', ' ').strip()
        except OSError:
            continue
        if int(pid) != os.getpid() and pattern.search(command) and not SKIP.search(command):
            found[pid] = command
    return found


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    seconds = float(sys.argv[2])
    commands = matching(re.compile(sys.argv[1]))
    before = {pid: sample(pid) for pid in commands}
    time.sleep(seconds)
    for pid, command in commands.items():
        try:
            cpu, read, write, calls = (b - a for a, b in zip(before[pid], sample(pid)))
        except OSError:
            print(f'{command[-60:]:<60} exited during the measurement')
            continue
        print(f'{command[-60:]:<60} cpu={cpu / seconds * 100:6.2f}% read={read / 1e6:7.2f}MB '
              f'write={write / 1e6:7.2f}MB io-calls={calls}')


if __name__ == '__main__':
    main()
