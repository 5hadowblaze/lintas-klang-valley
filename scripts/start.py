"""Start the built web application with its local simulation API."""
import os
import subprocess
import sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
os.chdir(root)
python = root / '.venv/bin/python'
if not (root/'dist/index.html').exists():
    subprocess.run(['npm','run','build'],check=True)
os.execv(str(python) if python.exists() else sys.executable, [str(python) if python.exists() else sys.executable,'-m','uvicorn','server.app:app','--host','127.0.0.1','--port',os.environ.get('PORT','8765')])
