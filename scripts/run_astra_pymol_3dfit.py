#!/usr/bin/env python3
"""Independent Astra-medium sessions; official prompts + PyMOL-only tools.
No proposal generation, chemical optimization, repair or ranking in this runner.
"""
from __future__ import annotations
import argparse, concurrent.futures, datetime, fcntl, hashlib, json, os, pathlib, signal, subprocess, threading, time
ROOT=pathlib.Path(__file__).resolve().parents[1]
RUN=ROOT/'runs/astra-medium-pymol-3dfit-20261117'
LOCK=threading.Lock()
STOP=threading.Event()
DISABLE=['apps','plugins','remote_plugin','browser_use','browser_use_external','browser_use_full_cdp_access','computer_use','in_app_browser','in_app_chat','multi_agent','multi_agent_v2','shell_tool','unified_exec','view_image','image_generation','goals','memories','hooks','skill_search','tool_suggest','code_mode','sleep_tool','personality','unbounded_connection_retries']
BASE='''You are completing one molecular generation task. Use only the task information and the supplied PyMOL tools. The receptor is already loaded. You may observe and edit using PyMOL. Submit the final ligand with pymol_submit and return the requested molecular output. No other data or tools are available. There is no external evaluator feedback during generation.\n'''
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(p,obj):
 p=pathlib.Path(p);tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');tmp.replace(p)
def build_command(case, out, timeout):
 inp=RUN/case['input_dir']
 config={
  'model_reasoning_effort':'medium','model_instructions_file':str(RUN/'base_instructions.txt'),
  'project_doc_max_bytes':0,'web_search':'disabled',
  'features.skip_host_skill_discovery':True,
  'features.code_mode_host':True,
  'mcp_servers.pymol.command':str(ROOT/'.molhands-env/bin/python'),
  'mcp_servers.pymol.args':[str(ROOT/'scripts/pymol_only_mcp.py'),'--pocket',str(inp/'pocket.pdb'),'--run',str(out)],
  'mcp_servers.pymol.startup_timeout_sec':60,
  'mcp_servers.pymol.tool_timeout_sec':90,
  'mcp_servers.pymol.required':True,
  'mcp_servers.pymol.tools.pymol_command.approval_mode':'approve',
  'mcp_servers.pymol.tools.pymol_view.approval_mode':'approve',
  'mcp_servers.pymol.tools.pymol_submit.approval_mode':'approve',
 }
 cmd=['codex','exec','--ignore-user-config','--ephemeral','--skip-git-repo-check','-s','workspace-write','-m','gpt-6-astra','--json','-C',str(out),'-o',str(out/'final.txt')]
 for feature in DISABLE:cmd+=['--disable',feature]
 for key,val in config.items():cmd+=['-c',key+'='+json.dumps(val)]
 cmd+=['-']
 return cmd, (inp/'prompt.txt').read_text()
def one(case, timeout):
 out=RUN/'outputs'/case['task_id'];out.mkdir(parents=True,exist_ok=True)
 result_file=out/'run_status.json'
 if result_file.exists():return json.loads(result_file.read_text())
 if STOP.is_set():return None
 cmd,prompt=build_command(case,out,timeout)
 save(out/'invocation.json',{'model':'gpt-6-astra','reasoning_effort':'medium','command':cmd,'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),'base_instructions_sha256':hashlib.sha256(BASE.encode()).hexdigest(),'timeout_seconds':timeout})
 status={'task_id':case['task_id'],'dataset':case['dataset'],'row_index':case['row_index'],'task':case['condition'],'started_at':now(),'status':'running'}
 save(out/'running.json',status)
 started=time.monotonic()
 with (out/'events.jsonl').open('w') as stdout,(out/'stderr.txt').open('w') as stderr:
  proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=stdout,stderr=stderr,start_new_session=True,cwd=out)
  try:proc.communicate(prompt.encode(),timeout=timeout);timed_out=False
  except subprocess.TimeoutExpired:
   os.killpg(proc.pid,signal.SIGTERM)
   try:proc.communicate(timeout=10)
   except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL);proc.communicate()
   timed_out=True
 status.update(ended_at=now(),wall_seconds=round(time.monotonic()-started,2),exit_code=proc.returncode,timed_out=timed_out)
 text=(out/'events.jsonl').read_text(); err=(out/'stderr.txt').read_text()
 usage={};tools=[];messages=[]
 for line in text.splitlines():
  try:e=json.loads(line)
  except ValueError:continue
  if e.get('type')=='turn.completed':usage=e.get('usage',{})
  item=e.get('item',{})
  if item.get('type')=='mcp_tool_call':tools.append({'server':item.get('server'),'tool':item.get('tool'),'status':item.get('status')})
  if e.get('type')=='error':messages.append(e.get('message'))
  if item.get('type')=='error':messages.append(item.get('message'))
 candidate=out/'candidate.sdf'
 status.update(usage=usage,tool_events=tools,errors=messages,candidate_sdf=str(candidate.relative_to(ROOT)) if candidate.exists() else None)
 status['status']='submitted' if candidate.exists() and candidate.stat().st_size>0 else ('timeout' if timed_out else 'no_submission')
 native_log=out/'tool_calls.jsonl'
 native_calls=len(native_log.read_text().splitlines()) if native_log.exists() else 0
 status['native_pymol_calls']=native_calls
 infra=not native_calls and (not usage or any(w in (text+err).lower() for w in ['usage limit','rate limit','not supported','unauthorized','401 unauthorized','mcp startup failed']))
 if infra and status['status']!='submitted':status['status']='infrastructure_error';STOP.set()
 save(result_file,status);(out/'running.json').unlink(missing_ok=True)
 with LOCK:
  with (RUN/'progress.jsonl').open('a') as f:f.write(json.dumps(status,ensure_ascii=False)+'\n')
  print(json.dumps({k:status[k] for k in ['task_id','status','wall_seconds','usage']},ensure_ascii=False),flush=True)
 return status

def main():
 global RUN
 p=argparse.ArgumentParser();p.add_argument('--run',type=pathlib.Path,default=RUN);p.add_argument('--limit',type=int);p.add_argument('--workers',type=int,default=2);p.add_argument('--timeout',type=int,default=600);p.add_argument('--dry-run',action='store_true');p.add_argument('--wait-lock',action='store_true');a=p.parse_args()
 RUN=a.run.resolve()
 RUN.mkdir(parents=True,exist_ok=True)
 lock=(RUN/'runner.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX if a.wait_lock else fcntl.LOCK_EX|fcntl.LOCK_NB)
 (RUN/'base_instructions.txt').write_text(BASE)
 manifest=json.loads((RUN/'manifest.json').read_text());cases=manifest['tasks']
 pending=[c for c in cases if not (RUN/'outputs'/c['task_id']/'run_status.json').exists()]
 if a.limit is not None:pending=pending[:a.limit]
 save(RUN/'execution_policy.json',{'model':'gpt-6-astra','reasoning_effort':'medium','workers':a.workers,'timeout_seconds_per_task':a.timeout,'pymol_tool_calls_per_task':60,'generations_per_condition':1,'extra_search_repair_scoring':False,'official_scoring':'CPU raw only: Parsed, RO5, Nheavy, PB Intra, PB Inter, pharmacophore SR; UniDock and optimized columns omitted','disabled_features':DISABLE,'base_instructions':BASE,'source_commit':manifest['benchmark']['commit'],'runner_sha256':hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()})
 if a.dry_run:
  case=pending[0];out=RUN/'outputs'/case['task_id'];cmd,prompt=build_command(case,out,a.timeout)
  print(json.dumps({'planned_tasks':len(cases),'pending_tasks':len(pending),'first_task':case['task_id'],'command':cmd,'prompt_chars':len(prompt)},ensure_ascii=False));return
 save(RUN/'runner_state.json',{'pid':os.getpid(),'started_at':now(),'status':'running','planned_pending':len(pending),'workers':a.workers})
 with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as ex:
  it=iter(pending);futures={}
  for _ in range(a.workers):
   c=next(it,None)
   if c:futures[ex.submit(one,c,a.timeout)]=c
  while futures:
   done,_=concurrent.futures.wait(futures,return_when=concurrent.futures.FIRST_COMPLETED)
   for f in done:
    c=futures.pop(f)
    try:f.result()
    except Exception as exc:
     STOP.set();print(json.dumps({'task_id':c['task_id'],'runner_error':str(exc)}),flush=True)
    if not STOP.is_set():
     c=next(it,None)
     if c:futures[ex.submit(one,c,a.timeout)]=c
 evaluation=subprocess.run([str(ROOT/'.molhands-env/bin/python'),str(ROOT/'scripts/evaluate_3dfit_cpu.py'),'--run',str(RUN)],capture_output=True,text=True)
 (RUN/'evaluation_stdout.txt').write_text(evaluation.stdout)
 (RUN/'evaluation_stderr.txt').write_text(evaluation.stderr)
 save(RUN/'runner_state.json',{'pid':os.getpid(),'ended_at':now(),'status':'stopped_on_infrastructure_error' if STOP.is_set() else 'requested_batch_finished','evaluation_exit_code':evaluation.returncode})
if __name__=='__main__':main()
