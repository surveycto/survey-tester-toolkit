"""Supplied-record comparison entry point; no server read-back route."""

import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from record_comparison import *


from record_comparison import main as local_main

def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ('readback',):
        from browser_setup import not_included
        return not_included(args[0])
    return local_main(args)

if __name__=='__main__':raise SystemExit(main())
