"""Deskbond Phone's own settings must not touch Deskbond's, and `phone` must keep the phone's serial."""
import json, os, re, subprocess, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with tempfile.TemporaryDirectory() as home:
    conf = os.path.join(home, ".config/deskbond"); os.makedirs(conf)
    main = os.path.join(conf, "config.json"); open(main, "w").write('{"here": "Studio"}')
    src = open(f"{ROOT}/phone/phone_link.py", encoding="utf-8").read()
    scope = {"json": json, "os": os, "HOME": home, "CONF_DIR": conf}
    exec(re.search(r"^CONF = .*$", src, re.M)[0] + "\n" + re.search(r"^def load_conf.*?(?=^def env)", src, re.M | re.S)[0], scope)
    c = scope["load_conf"](); c["sim"] = 2; scope["save_conf"](c)
    assert open(main).read() == '{"here": "Studio"}' and scope["load_conf"]() == {"call_control": True, "sim": 2}
    env = os.path.join(conf, "phone.env"); open(env, "w").write("PHONE_IP=192.0.2.7\nPHONE_SERIAL=abc123\n")
    save = re.search(r"^PHONE_IP=\"\".*$", open(f"{ROOT}/bin/phone").read(), re.M)[0] + '\n. "$CONF"\n' + re.search(r"^save_conf\(\) \{.*?^\}", open(f"{ROOT}/bin/phone").read(), re.M | re.S)[0]
    subprocess.run(["bash", "-euc", save + "\nPHONE_IP=192.0.2.9; save_conf"], check=True, env={**os.environ, "CONF": env, "CONF_DIR": conf})
    assert "PHONE_SERIAL=abc123" in open(env).read() and "192.0.2.9" in open(env).read()
print("phone settings: all pass")
