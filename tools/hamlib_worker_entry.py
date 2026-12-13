"""Small console entry point; QProcess supplies private stdin/stdout pipes."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from psdock.hamlib_worker import main

if __name__=='__main__':raise SystemExit(main())
