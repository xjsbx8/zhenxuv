"""Stable single-argument launcher for a user-created Doubao Work connector."""
import os
import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    os.environ["FRAME_TOOL_PROFILE"] = "doubao-flash"
    os.environ["PYTHONUTF8"] = "1"
    runpy.run_path(str(Path(__file__).with_name("agent.py")), run_name="__main__")
