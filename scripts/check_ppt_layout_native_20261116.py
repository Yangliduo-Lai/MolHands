#!/usr/bin/env python3
"""Read-only bounds check of the currently open, current local presentation."""
import argparse
import json
from pathlib import Path
import subprocess
from pptx import Presentation

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'runs/full-layout-20261116'


def main(first,last):
    p=Presentation(ROOT/'MolHands.pptx');pairs=[];meta={}
    for n in range(first,last+1):
        for i,sh in enumerate(p.slides[n-1].shapes,1):
            if sh.has_text_frame and sh.text.strip():
                pairs.append(f'{{{n},{i}}}');meta[(n,i)]={'shape_id':sh.shape_id,'name':sh.name,'text':sh.text}
    script='''with timeout of 30 seconds
tell application "Microsoft PowerPoint"
set p to active presentation
if (full name of p as text) is not "/Users/cqmrl/develop/MolHands/MolHands.pptx" then error "Wrong presentation"
set outputText to ""
repeat with pair in {'''+','.join(pairs)+'''}
set n to item 1 of pair
set i to item 2 of pair
set sh to shape i of slide n of p
set tf to text frame of sh
set tr to text range of tf
set outputText to outputText & (n as text) & tab & (i as text) & tab & (word wrap of tf as text) & tab & (bounds height of tr as text) & tab & (height of sh as text) & tab & (bounds width of tr as text) & tab & (width of sh as text) & linefeed
end repeat
return outputText
end tell
end timeout'''
    try:
        r=subprocess.run(['osascript','-e',script],capture_output=True,text=True,timeout=35)
        result={'range':[first,last],'exit':r.returncode,'error':r.stderr,'checks':[]}
        for line in r.stdout.splitlines():
            a=line.split('\t')
            if len(a)==7:
                n,i,wrap,bh,h,bw,w=a;n=int(n);i=int(i)
                result['checks'].append({'page':n,'index':i,'wrap':wrap,'bounds_h':float(bh),'h':float(h),'bounds_w':float(bw),'w':float(w),**meta[(n,i)]})
        result['overflow']=[x for x in result['checks'] if x['bounds_h']>x['h']+.6 or x['bounds_w']>x['w']+.6]
        result['complete']=len(result['checks'])==len(pairs)
    except subprocess.TimeoutExpired:
        result={'range':[first,last],'timeout':True}
    (RUN/f'native_check_{first:02d}_{last:02d}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='checks'},ensure_ascii=False))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('first',type=int);a.add_argument('last',type=int);v=a.parse_args();main(v.first,v.last)
