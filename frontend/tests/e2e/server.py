import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend"))

with TemporaryDirectory(prefix="campus-hub-e2e-") as directory:
    os.environ["CAMPUS_HUB_DB_PATH"] = str(Path(directory) / "test.db")
    os.environ["CAMPUS_HUB_DISABLE_SCHEDULER"] = "1"
    uvicorn.run("app.main:app", host="127.0.0.1", port=18753)
