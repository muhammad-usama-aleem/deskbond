"""Does deskflow-core still accept clients after the laptop slept and one client vanished meanwhile?

  gcc -shared -fPIC -O1 -U_FORTIFY_SOURCE -o slow.so slow.c -ldl
  cp .../deskflow-core core.old       (the build to test, beside this file; any core.NAME)
  python3 wake.py core.old 4 1        4 rounds as copy number 1; other numbers can run side by side

Pauses the server for 10 s (a suspend) and, only around the wake-up, slows its network thread by 60 ms so the two
threads meet. Deskflow 1.27.0 went deaf in 8 of 8 copies, with reconnect-deadlock.patch in 0 of 8. Uses its own
hidden display, port (24990 + the number) and settings; never touches your Deskflow."""
import os, re, signal, socket, ssl, struct, subprocess, sys, threading, time
T = os.path.dirname(os.path.abspath(__file__)); CORE, ROUNDS = sys.argv[1], int(sys.argv[2])
FLOOD = len(sys.argv) > 3; K = int(sys.argv[3]) if FLOOD else 0; N, PORT, DISP = 12, 24990 + K, f":{93 + K}"
rc = 0; s_gone = set(); arm = f"{T}/arm{K}"
names = [f"c{i}" for i in range(N)]
cert = f"{T}/test.pem"
if not os.path.exists(cert):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=test", "-keyout", f"{T}/k", "-out", f"{T}/c"], check=True, capture_output=True)
    open(cert, "w").write(open(f"{T}/k").read() + open(f"{T}/c").read())
chain = ["SRV"] + names
links = "".join(f"\t{a}:\n" + (f"\t\tright = {chain[i+1]}\n" if i + 1 < len(chain) else "") + (f"\t\tleft = {chain[i-1]}\n" if i else "") for i, a in enumerate(chain))
open(f"{T}/server{K}.conf", "w").write("section: links\n" + links + "end\nsection: options\nend\n")
open(f"{T}/test{K}.conf", "w").write(f"[core]\ncomputerName=SRV\nport={PORT}\ncoreMode=2\n[log]\nlevel=DEBUG\n[security]\ntlsEnabled=true\ncheckPeerFingerprints=false\ncertificate={cert}\n[server]\nexternalConfig=true\nexternalConfigFile={T}/server{K}.conf\n"
    + "[internalConfig]\nhotkeys\\size=0\n" + "".join(f"screens\\{i+1}\\name={a}\n" for i, a in enumerate(chain)) + f"screens\\size={len(chain)}\n"
    + "".join(f"[computer_{a}]\nname={a}\naliases=@Invalid()\nhalfDuplexCapsLock=false\nhalfDuplexNumLock=false\nhalfDuplexScrollLock=false\nmodifierAlt=alt\nmodifierAltGr=altgr\nmodifierCtrl=ctrl\nmodifierMeta=meta\nmodifierShift=shift\nmodifierSuper=super\nswitchCornerBottomLeft=false\nswitchCornerBottomRight=false\nswitchCornerTopLeft=false\nswitchCornerTopRight=false\nswitchCornerSize=0\nxtestIsXineramaUnaware=false\n" for a in chain))
x = subprocess.Popen(["Xvfb", DISP, "-screen", "0", "800x600x24", "-nolisten", "tcp"], stderr=subprocess.DEVNULL); time.sleep(1.5)
env = dict(os.environ, DISPLAY=DISP); env.pop("WAYLAND_DISPLAY", None); env.pop("XAUTHORITY", None)
log = open(f"{T}/{CORE}{K}.log", "w")
p = subprocess.Popen(["flatpak", "run", "--user", "--unshare=ipc", f"--env=LD_PRELOAD={T}/slow.so", f"--env=ARM={arm}", f"--filesystem={T}", f"--command={T}/{CORE}", "org.deskflow.deskflow", "--new-instance", "--settings", f"{T}/test{K}.conf", "server"], env=env, stdout=log, stderr=log, start_new_session=True)
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
def recvn(s, n):
    b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c: raise EOFError
        b += c
    return b
def client(name, timeout=5):
    s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", PORT), timeout)); s.settimeout(timeout)
    send = lambda b: s.sendall(struct.pack(">I", len(b)) + b)
    recv = lambda: recvn(s, struct.unpack(">I", recvn(s, 4))[0])
    h = recv(); proto = h[:7]
    send(proto + struct.pack(">HH", 1, 8) + struct.pack(">I", len(name)) + name.encode())
    while recv()[:4] != b"QINF": pass
    send(b"DINF" + struct.pack(">7h", 0, 0, 800, 600, 0, 400, 300))
    def pump():
        try:
            while True:
                
                    if recv()[:4] == b"CALV" and not getattr(s, "gone", 0): send(b"CALV"); s_gone.add(s)
                    if s in s_gone:
                        while True: recv()  # answered once, then vanished
        except Exception: pass
    threading.Thread(target=pump, daemon=True).start()
    return s
def core_pid():
    for e in os.listdir("/proc"):
        try:
            if e.isdigit() and open(f"/proc/{e}/cmdline").read().startswith(f"{T}/{CORE}\0") and f"test{K}.conf" in open(f"/proc/{e}/cmdline").read(): return int(e)
        except OSError: pass
try:
    for _ in range(40):
        try: socket.create_connection(("127.0.0.1", PORT), 1).close(); break
        except OSError: time.sleep(0.5)
    else: raise SystemExit("server never started")
    pid = core_pid(); fds0 = len(os.listdir(f"/proc/{pid}/fd"))
    if FLOOD:
        def flood(name):  # keeps sending while the server drops it for a nonsense message
            try:
                s = client(name, 6); time.sleep(4); os.kill(pid, signal.SIGSTOP); open(arm, 'w').close(); time.sleep(10); os.kill(pid, signal.SIGCONT); time.sleep(1); s.shutdown(socket.SHUT_RDWR); s.close(); time.sleep(1)
            except Exception: pass
        t0 = time.time()
        for r in range(1, ROUNDS + 1):
            ts = [threading.Thread(target=flood, args=(n,), daemon=True) for n in [names[(r - 1) % 8]]]
            [t.start() for t in ts]; [t.join(20) for t in ts]; os.path.exists(arm) and os.remove(arm)
            try: client("c9", 8).close()
            except Exception as e: print(f"flood {K}: DEAF after {r} rounds of asleep and awake again ({type(e).__name__})"); rc = 1; break
            if time.time() - t0 > 50: break
        if not rc: print(f"flood {K}: ok after {r} rounds of asleep and awake again in {time.time()-t0:.0f}s, still lets clients in")
        ROUNDS = 0
    for r in range(1, ROUNDS + 1):
        try: socks = [client(n) for n in names]
        except Exception as e: print(f"round {r}: DEAF, clients can't connect ({type(e).__name__})"); rc = 1; break
        os.kill(pid, signal.SIGSTOP); time.sleep(12); os.kill(pid, signal.SIGCONT); time.sleep(3)
        for s in socks:
            try: s.close()
            except OSError: pass
        try: client("c0", 6).close()
        except Exception as e: print(f"round {r}: DEAF after the freeze ({type(e).__name__})"); rc = 1; break
        time.sleep(1.5); print(f"round {r}: ok, still lets clients in; open files {len(os.listdir(f'/proc/{pid}/fd'))} (start {fds0})", flush=True)
finally:
    q = core_pid()
    if q and rc and os.environ.get("BT"):
        time.sleep(3); subprocess.run(["sh", os.environ["BT"], str(q)])
    if q: os.kill(q, signal.SIGKILL)
    if os.path.exists(arm): os.remove(arm)
    x.terminate()
sys.exit(rc)
