"""Readiness for local preparation, configured browser, fallback and reporting. No account setup."""

import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import json
import argparse
from pathlib import Path
import paths
from runtime_discovery import *

CATEGORY={'runtime_not_installed':'missing_software','runtime_dependency_missing':'installation',
          'component_missing':'component_integrity','component_identity_mismatch':'component_integrity'}

def discover(path=None,browser_check=local_call,*,launch=True,home=None):
    checks={'package':{'status':'verified','version':paths.VERSION,'edition':paths.EDITION,'location':str(paths.PACKAGE)},
            'package_files':package_files(),'shared_modules':shared_modules()}
    runtime=paths.current_runtime(home)
    checks['runtime']={'status':'verified' if runtime else 'runtime_not_installed'}
    for role in PYTHON_MODULES:
        checks[role]=python_status(paths.venv_python(runtime['path']),role) if runtime else {'status':'runtime_not_installed'}
    checks['browser_runtime']=browser_status(find_node(),Path(runtime['path'])/'node',launch=launch,browser_check=browser_check) if runtime else {'status':'runtime_not_installed'}
    checks['configuration']={'status':'not_required','note':'Use a workbook and browser console or supplied test link. No saved server account is needed.'}
    failures=[]
    setup_states=[]
    for key,item in checks.items():
        if item['status'] not in ('verified','not_packaged','not_required','not_checked','disabled'):
            item['category']=CATEGORY.get(item['status'],'execution')
            if item['status']=='runtime_not_installed' or key=='browser_runtime':
                item['kind']='setup_state'
                setup_states.append(key)
            else:
                failures.append(key)
    package_ok=all(checks[k]['status'] in ('verified','not_packaged') for k in ('package_files','shared_modules'))
    prep=package_ok and checks['preparation_runtime']['status']=='verified'
    reporting=package_ok and checks['reporting_runtime']['status']=='verified'
    return {'package_version':paths.VERSION,'edition':paths.EDITION,'routes_included':['browser'],'checks':checks,
            'capabilities':{'knowledge':'check_via_host','case_preparation':'ready' if prep else 'pending',
             'reporting':'ready' if reporting else 'pending','browser_preparation':'ready' if prep else 'pending',
             'browser':'check_via_host','configured_browser':'check_via_host',
             'packaged_browser':'locally_ready' if checks['browser_runtime']['status']=='verified' else
              checks['browser_runtime']['status'] if checks['browser_runtime']['status'] in ('not_checked','disabled') else 'pending'},
            'failures':failures,'setup_states':setup_states, 'route_notes':[],
            'next_actions':([{'action':'Run setup.py install for the local runtime.'}] if not runtime else []),
            'server_contact':False,'credentials_checked':False,'authentication_verified':False}

def discover_project(project,*,launch=True):return discover(launch=launch)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--no-launch',action='store_true');p.add_argument('--python-for');a=p.parse_args()
    if a.python_for:
        from runtime_setup import cmd_python
        a.role=a.python_for;a.path_only=False
        if a.role not in paths.EDITION_INFO['python_roles']:
            p.error(f"unknown runtime role {a.role!r}. Valid roles in this edition: {', '.join(paths.EDITION_INFO['python_roles'])}. This edition tests through the browser only.")
        cmd_python(a)
    else:print(json.dumps(discover(launch=not a.no_launch),indent=2))
