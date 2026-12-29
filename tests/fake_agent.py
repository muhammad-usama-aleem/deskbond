#!/usr/bin/python3
"""Stands in for `ssh laptop run-agent.sh`: says hello like the real agent, then waits."""
import json, struct, sys, time
data = json.dumps({"type": "hello"}).encode()
sys.stdout.buffer.write(struct.pack(">I", len(data)) + data); sys.stdout.buffer.flush()
while sys.stdin.buffer.read1(65536):
    pass
