"""
External Bind Guard — minimal test suite.
Runs gateway subprocess with different HERMES_LIVE_HOST/TOKEN combos, checks startup pass/fail.
"""
import subprocess, sys, time, os

GW = "/home/ubuntu/hermes-live/gateway/main.py"
TOKEN = "vflryHBBtgyfbBsC20CO3tzGnCyUKHwvFu695nIk0p8"

def run_gw(host, token=None, timeout=6):
    env = os.environ.copy()
    env["HERMES_LIVE_HOST"] = host
    env["HERMES_LIVE_PORT"] = "8655"  # avoid clashing with running gateway
    if token is None:
        env.pop("HERMES_LIVE_TOKEN", None)
    else:
        env["HERMES_LIVE_TOKEN"] = token
    p = subprocess.Popen([sys.executable, GW], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill(); out, err = p.stdout.read(), p.stderr.read()
        return True, "started (timeout=running)"
    return False, (out + err).decode()[-300:]

results = []
# 1. 127.0.0.1 + no token -> PASS (should start/run)
ok, msg = run_gw("127.0.0.1", None)
results.append(("127.0.0.1 + no token", ok, msg[:60]))
# 2. localhost + no token -> PASS
ok, msg = run_gw("localhost", None)
results.append(("localhost + no token", ok, msg[:60]))
# 3. ::1 + no token -> PASS
ok, msg = run_gw("::1", None)
results.append(("::1 + no token", ok, msg[:60]))
# 4. 0.0.0.0 + no token -> FAIL (should refuse)
ok, msg = run_gw("0.0.0.0", None)
results.append(("0.0.0.0 + no token", (not ok) and "Refusing" in msg, msg[:60]))
# 5. 0.0.0.0 + token -> PASS (should start)
ok, msg = run_gw("0.0.0.0", TOKEN)
results.append(("0.0.0.0 + token", ok, msg[:60]))
# 6. external IP + no token -> FAIL (should refuse)
ok, msg = run_gw("192.168.1.100", None)
results.append(("external IP + no token", (not ok) and "Refusing" in msg, msg[:60]))

print("=== EXTERNAL BIND GUARD TESTS ===")
allpass = True
for name, passed, msg in results:
    print(f"  {'PASS' if passed else 'FAIL'} | {name} | {msg}")
    if not passed: allpass = False
print(f"\nRESULT: {'ALL PASS' if allpass else 'SOME FAIL'}")
