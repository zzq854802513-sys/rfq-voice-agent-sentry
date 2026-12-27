import os, subprocess, sys

def run(variant):

    env={**os.environ,"AGENT_VARIANT":variant}

    out=subprocess.run([sys.executable,"run_agent.py"],capture_output=True,text=True,env=env)

    assert out.returncode==0, out.stderr

    return out.stdout

before, after = run("before"), run("after")

assert '"product": "glove"' in before and '"quantity": 100,' in before

assert '"product": "bath towel"' in after and '"quantity": 100000' in after

assert "cotton, 70x140 cm, cotton" in before

assert "cotton, 70x140 cm, cotton" not in after

assert '"destination_country": "netherlands"' in after

print("PASS before/after bug reproduction + fixes")
