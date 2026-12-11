"""Run the desk's local output hook on one artifact."""
import argparse,json,time
from pathlib import Path
from integrated_desk.hook import check

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('file',type=Path);p.add_argument('--run-folder',type=Path,required=True);a=p.parse_args();start=time.perf_counter()
 try:print(json.dumps(check(a.file,a.run_folder)));return 0
 except Exception as e:print('Hook failed: '+str(e));return 1
 finally:print(f'Hook elapsed seconds: {time.perf_counter()-start:.6f}')
if __name__=='__main__':raise SystemExit(main())
