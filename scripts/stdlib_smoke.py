"""Check the public stdlib surface without site packages."""
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import cli_args
    assert cli_args.__all__
