from pathlib import Path

assert Path("/app/unique.txt").read_text().split() == ["ravi", "mei"]
