import json
import time
from pathlib import Path

assert Path("/app/user.txt").read_text().strip() == "asha"
assert json.loads(Path("/app/token.json").read_text())["expires"] > time.time(), "token expired"
