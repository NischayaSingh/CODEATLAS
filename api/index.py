import os
import sys
from pathlib import Path

from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ["CODEATLAS_DATA"] = "/tmp/codeatlas"
from codeatlas.api import app as backend

app = FastAPI()
app.mount("/api", backend)
