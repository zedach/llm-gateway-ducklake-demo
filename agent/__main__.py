"""`python -m agent replay` runs the scripted agent scenario; `python -m agent reset` undoes it."""
import sys

from agent import replay, reset

COMMANDS = {"replay": replay.main, "reset": reset.main}

if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "replay"
    if command not in COMMANDS:
        print(f"usage: python -m agent [{'|'.join(COMMANDS)}]", file=sys.stderr)
        sys.exit(2)
    sys.exit(COMMANDS[command]())
