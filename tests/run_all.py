"""Run every test file, a few at the same time. No Ollama needed:
    python tests/run_all.py
"""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
AT_ONCE = 3          # more would only fight over the processor


def run(file: Path) -> tuple[str, int, str]:
    done = subprocess.run([sys.executable, "-W", "ignore", str(file)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
    return file.name, done.returncode, done.stdout + done.stderr


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    files = sorted(FOLDER.glob("test_*.py"), key=lambda f: f.name != "test_ocr.py")     # the slowest first
    with ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(run, files))
    for name, code, output in results:
        if code:
            print(f"----- {name} -----\n{output}")
    for name, code, output in results:
        last = next((line for line in reversed(output.splitlines()) if "tests passed" in line), "no result")
        print(f"{'FAILED' if code else 'ok':7}{name:28}{last}")
    sys.exit(any(code for _, code, _ in results))
