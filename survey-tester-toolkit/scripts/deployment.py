"""Local test-copy entry point. Upload through the browser console."""

import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from workbook import *
from workbook import _settings, _rewrite_id


from workbook import main as local_main

def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ('upload', 'readback'):
        from browser_setup import not_included
        return not_included(args[0])
    return local_main(args)

if __name__=='__main__':raise SystemExit(main())
