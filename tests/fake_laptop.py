#!/usr/bin/python3
"""A stand-in second computer for the mouse and keyboard server: connects over TLS and stays. fake_laptop.py NAME PORT"""
import socket, ssl, struct, sys, time
name, port = sys.argv[1], int(sys.argv[2])
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port), 5)); s.settimeout(None)
def recvn(n):
    b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c: raise SystemExit("closed")
        b += c
    return b
recv = lambda: recvn(struct.unpack(">I", recvn(4))[0]); send = lambda b: s.sendall(struct.pack(">I", len(b)) + b)
send(recv()[:7] + struct.pack(">HH", 1, 8) + struct.pack(">I", len(name)) + name.encode())
while recv()[:4] != b"QINF": pass
send(b"DINF" + struct.pack(">7h", 0, 0, 800, 600, 0, 400, 300))
while True:
    if recv()[:4] == b"CALV": send(b"CALV")
