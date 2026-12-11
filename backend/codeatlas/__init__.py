"""CodeAtlas local code intelligence."""

from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path.cwd() / ".env", override=False)
