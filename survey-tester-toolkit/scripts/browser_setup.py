"""Local browser setup choices; records no credentials and sends no requests."""
import argparse,json,sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths

def options():
    return {'options':[
        {'route':'browser_assisted','label':'Sign in and let the assistant upload',
         'description':'You sign in privately, then hand the browser back. The assistant uploads the approved working copy and attachments through the console.'},
        {'route':'user_prepared_link','label':'Upload the copy and provide a test link',
         'description':'You sign in privately and upload the prepared copy and attachments. The assistant uses the test link you provide to run the approved cases.'}],
        'note':'Choose one of these browser setup options.'}

def not_included(operation):
    answer = options()
    answer.update(status='not_included', requested_operation=operation,
                  note='This request is not included in this edition. Use one of the two browser setup options; no saved account is needed.')
    print(json.dumps(answer, indent=2))
    return 1


def main():
    p=argparse.ArgumentParser(description=__doc__);p.parse_args();print(json.dumps(options(),indent=2))
if __name__=='__main__':main()
