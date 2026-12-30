"""Second pass with no language benchmark running concurrently. Use a distinct output directory."""
from pathlib import Path

import execution
import pty_probe
import speech_probe
import json

results = Path(__file__).resolve().parent / "repeat"
results.mkdir(exist_ok=True)
execution.HERE = results
speech_probe.HERE = results
speech_probe.main()
execution.main()
data = pty_probe.test()
print(data)
(results/"pty.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf8")
