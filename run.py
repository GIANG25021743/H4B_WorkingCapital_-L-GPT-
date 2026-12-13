"""Run deterministic batch, independent output verification and unit/regression tests."""
from evaluate import run
from verify import verify
from engine import O, ROOT
import subprocess, sys, re
if __name__=='__main__':
    run()
    ok=verify()
    result=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-v'],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8')
    log=re.sub(r'Ran (\d+) tests? in [\d.]+s',r'Ran \1 tests (duration omitted for reproducibility)',result.stdout)
    (O/'unit_test_log.txt').write_text(log,encoding='utf-8'); print(log)
    raise SystemExit(0 if ok and result.returncode==0 else 1)
