"""Local runtime setup. Browser sign-in stays private; no server account is saved."""
import argparse,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import paths
from runtime_setup import *

def main():
    if len(sys.argv) > 1 and sys.argv[1] in ('configure', 'select-group'):
        from browser_setup import not_included
        return not_included(sys.argv[1])
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    c=sub.add_parser('check');c.add_argument('--project');c.add_argument('--no-launch',action='store_true');c.add_argument('--out',type=Path)
    i=sub.add_parser('install');i.add_argument('--project',help='accepted so check and install take the same options; install does not use it (the runtime is per user, not per project)')
    for name in ('python','node','wheelhouse','npm-cache'):i.add_argument('--'+name)
    for name in ('skip-browser','no-launch','reinstall'):i.add_argument('--'+name,action='store_true')
    b=sub.add_parser('browser-host');b.add_argument('action');b.add_argument('project');b.add_argument('arguments',nargs=argparse.REMAINDER)
    y=sub.add_parser('python');y.add_argument('--role',default='preparation_runtime');y.add_argument('--path-only',action='store_true')
    sub.add_parser('routes')
    c=sub.add_parser('configure',help='Explain the two browser setup choices.');c.add_argument('unused',nargs=argparse.REMAINDER)
    a=p.parse_args()
    if a.command == 'python' and a.role not in paths.EDITION_INFO['python_roles']:
        if a.role != 'server_runtime':
            p.error('unknown runtime role %r. Valid roles in this edition: %s. This edition tests through the browser only.'
                    % (a.role, ', '.join(sorted(paths.EDITION_INFO['python_roles']))))
        from browser_setup import not_included
        return not_included(a.role)
    if a.command in ('routes','configure'):
        from browser_setup import options
        print(json.dumps(options(),indent=2));return
    {'check':cmd_check,'install':cmd_install,'python':cmd_python,'browser-host':cmd_browser_host}[a.command](a)
if __name__=='__main__':raise SystemExit(main())
