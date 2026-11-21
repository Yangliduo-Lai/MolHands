#!/usr/bin/env python3
"""Read-only terminal progress for the 100-case CPU pilot. Ctrl-C exits monitor only."""
import argparse, collections, datetime, json, pathlib, sys, time
ROOT=pathlib.Path(__file__).resolve().parents[1]
def read(p,default=None):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return default

def render(run):
 m=read(run/'manifest.json',{});tasks=m.get('tasks',[]);counts=collections.Counter();active=0
 for t in tasks:
  d=run/'outputs'/t['task_id'];s=read(d/'run_status.json')
  if s:counts[s['status']]+=1
  elif (d/'running.json').exists():active+=1
 total=len(tasks);done=sum(counts.values());n=int(40*done/total) if total else 0
 state=read(run/'runner_state.json',{});state.setdefault('workers',read(run/'execution_policy.json',{}).get('workers','—'));switch=read(run/'concurrency_change.json',{})
 submitted=counts['submitted'];infra=counts['infrastructure_error'];failed=done-submitted-infra
 lines=[f"MolHands · Astra medium + PyMOL · {datetime.datetime.now():%H:%M:%S}",f"[{'█'*n}{'░'*(40-n)}] {done}/{total}  {100*done/total if total else 0:.1f}%",f"已提交 {submitted} | 未提交/超时 {failed} | 连接故障 {infra}",f"运行中 {active} | 等待 {max(0,total-done-active)} | 并发上限 {state.get('workers','—')}"]
 if switch and done<total and state.get('workers')!=switch.get('target_workers'):lines.append(f"正在切换至 {switch['target_workers']} 并发：等待旧批次当前任务收尾")
 lines.append('运行器：'+state.get('status','未知'))
 e=read(run/'cpu_evaluation.json')
 lines.append(f"CPU 评测：已汇总 {e['summary']['completed_tasks']} 条" if e else 'CPU 评测：整批生成结束后自动汇总')
 lines.append('此进度统计生成尝试；已提交不代表质量合格。Ctrl+C 仅退出监视。')
 return '\n'.join(lines)
def main():
 p=argparse.ArgumentParser();p.add_argument('--run',type=pathlib.Path,default=ROOT/'runs/astra-medium-pymol-3dfit-cpu100-20261117');p.add_argument('--interval',type=float,default=2);p.add_argument('--once',action='store_true');a=p.parse_args()
 try:
  while True:
   print(('\033[2J\033[H' if sys.stdout.isatty() and not a.once else '')+render(a.run),flush=True)
   if a.once:break
   time.sleep(max(.2,a.interval))
 except KeyboardInterrupt:print('\n已退出监视；实验继续运行。')
if __name__=='__main__':main()
