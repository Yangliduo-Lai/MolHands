#!/usr/bin/env python3
"""Thin native PyMOL MCP interface. No generator, repair, scoring or minimizer."""
import argparse, ast, base64, json, os, pathlib, sys, time
p=argparse.ArgumentParser();p.add_argument('--pocket',required=True);p.add_argument('--run',required=True);p.add_argument('--max-calls',type=int,default=60);a=p.parse_args()
out=pathlib.Path(a.run);out.mkdir(parents=True,exist_ok=True)
wire=os.dup(1);os.dup2(2,1)
import pymol2
pm=pymol2.PyMOL();pm.start();cmd=pm.cmd
cmd.load(a.pocket,'receptor');cmd.hide('everything');cmd.show('sticks','receptor');cmd.color('gray70','receptor');cmd.bg_color('white');cmd.orient('receptor')
original=cmd.get_pdbstr('receptor');calls=0;sealed=False
allowed={'fragment','pseudoatom','bond','unbond','attach','fuse','edit','unpick','h_add','alter_state','alter','translate','rotate','set_dihedral','remove','create','select','show','hide','color','zoom','orient','turn','move','get_distance','get_angle','get_dihedral','get_model','count_atoms','delete','set_name'}
props={'x','y','z','elem','name','formal_charge','valence','resn','resi','chain','segi','b','q'}
def expression_ok(s):
 tree=ast.parse(s)
 for n in ast.walk(tree):
  if not isinstance(n,(ast.Module,ast.Assign,ast.Expr,ast.Tuple,ast.List,ast.Name,ast.Load,ast.Store,ast.Constant,ast.BinOp,ast.UnaryOp,ast.Add,ast.Sub,ast.Mult,ast.Div,ast.USub,ast.UAdd,ast.Pow,ast.Mod)):
   raise ValueError('Only numeric arithmetic and literal atom-property assignments are available.')
  if isinstance(n,ast.Name) and n.id not in props:raise ValueError('Unsupported atom property')
def execute(name,args):
 global sealed,calls
 if sealed:raise ValueError('Candidate already submitted.')
 if name!='pymol_submit' and calls>=a.max_calls:raise ValueError('Tool budget exhausted. Submit your current ligand.')
 calls+=1
 if name=='pymol_command':
  op=args['command'];kw=json.loads(args.get('arguments_json','{}'))
  if op not in allowed:raise ValueError('Unavailable native command')
  if not isinstance(kw,dict):raise ValueError('arguments_json must encode an object of named PyMOL arguments')
  if any(k in kw for k in ('_self','space','filename','source')):raise ValueError('Unsupported argument')
  if op in {'alter','alter_state'}:expression_ok(kw.get('expression',''))
  # No embedded Python in native selectors or arguments.
  for v in kw.values():
   if isinstance(v,str) and (';' in v or '\n' in v or '__' in v):raise ValueError('Unsupported control characters')
  result=getattr(cmd,op)(**kw)
  if cmd.get_pdbstr('receptor')!=original:
   cmd.delete('receptor');cmd.load(a.pocket,'receptor')
   raise ValueError('Receptor is immutable; receptor restored. Edit only your ligand.')
  if op=='get_model':result={'atoms':[{'index':x.index,'name':x.name,'element':x.symbol,'coord':x.coord,'formal_charge':x.formal_charge} for x in result.atom],'bonds':[{'indices':x.index,'order':x.order} for x in result.bond]}
  return [{'type':'text','text':json.dumps(result,default=str)}]
 if name=='pymol_view':
  path=out/f'view_{calls:03d}.png';cmd.png(str(path),width=900,height=700,ray=1,quiet=1)
  return [{'type':'image','mimeType':'image/png','data':base64.b64encode(path.read_bytes()).decode()}]
 if name=='pymol_submit':
  sel=args['selection']
  if cmd.count_atoms(f'({sel}) and receptor'):raise ValueError('Select only your ligand, not receptor atoms')
  n=cmd.count_atoms(sel)
  if not n:raise ValueError('Empty ligand selection')
  cmd.save(str(out/'candidate.sdf'),sel,format='sdf');sealed=True
  return [{'type':'text','text':f'Submitted {n} atoms as candidate.sdf, without optimization or repair.'}]
 raise ValueError('Unknown tool')
def schema(properties,required):return {'type':'object','properties':properties,'required':required,'additionalProperties':False}
tools=[{'name':'pymol_command','description':'Execute a native PyMOL command with named arguments encoded as JSON. Receptor object is immutable. Create and edit your ligand in separate objects. No external files, Python scripts, chemical generator, minimization or evaluator. Available commands: '+', '.join(sorted(allowed))+'. Example: command="fragment", arguments_json={"name":"benzene","object":"ligand"}. For coordinates use alter_state(state=1,selection=...,expression="x=1.0") with separate assignments per call (semicolons unavailable). Native PyMOL argument names apply. get_model returns atoms and bonds.','inputSchema':schema({'command':{'type':'string','enum':sorted(allowed)},'arguments_json':{'type':'string'}},['command','arguments_json'])}, {'name':'pymol_view','description':'Render the current PyMOL camera view, using CPU rendering. Use native orient, zoom and turn to observe other views.','inputSchema':schema({},[])}, {'name':'pymol_submit','description':'Save your final ligand selection as SDF with its current bonds and coordinates. No optimization, repair or scoring. Ends editing.','inputSchema':schema({'selection':{'type':'string'}},['selection'])}]
for line in sys.stdin:
 try:
  req=json.loads(line);rid=req.get('id');method=req.get('method')
  if rid is None:continue
  if method=='initialize':res={'protocolVersion':req.get('params',{}).get('protocolVersion','2024-11-05'),'capabilities':{'tools':{}},'serverInfo':{'name':'native-pymol-only','version':'1.0'}}
  elif method=='tools/list':res={'tools':tools}
  elif method=='ping':res={}
  elif method=='tools/call':
   par=req['params'];start=time.time();err=None
   try:content=execute(par['name'],par.get('arguments',{}))
   except Exception as exc:err=str(exc);content=[{'type':'text','text':err}]
   with (out/'tool_calls.jsonl').open('a') as f:f.write(json.dumps({'time':start,'name':par['name'],'arguments':par.get('arguments',{}),'error':err,'seconds':time.time()-start,'call':calls})+'\n')
   res={'content':content,'isError':err is not None}
  else:
   os.write(wire,(json.dumps({'jsonrpc':'2.0','id':rid,'error':{'code':-32601,'message':'Method not found'}})+'\n').encode());continue
  os.write(wire,(json.dumps({'jsonrpc':'2.0','id':rid,'result':res})+'\n').encode())
 except Exception as exc:
  print(str(exc),file=sys.stderr)
pm.stop()
