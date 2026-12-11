"""Paired release replays on ephemeral Linux runners using the shipped tools."""
from pathlib import Path
import subprocess as sp
import sys,os,time,hashlib,shutil,json,re,collections
wd=Path.cwd()
out=wd/'results'
out.mkdir(exist_ok=True)
case,pair=sys.argv[1],int(sys.argv[2])
fixtures=json.loads((wd/'replay/fixtures.json').read_text())
plans={
 'uv22549':(['22549'],'check'),
 'serc2427':(['2427'],'check'),
 'uv22878':(['22878'],'build --profile fast-build -p uv-settings --lib'),
 'uv22878dev':(['22878'],'build -p uv-settings --lib'),
 'uv23122':(['23122'],'build --profile fast-build -p uv-resolver --lib'),
 'netrc':(['99a032','98d6db'],'check -p uv-netrc'),
 'terminal':(['788b9d','586bd4'],'check -p codex-terminal-detection'),
 'stdlib':(['97b2bd','89dd9d'],'check -p ruff_python_stdlib'),
 'ruff28772':(['28772'],'build -p ruff --bin ruff'),
 'ruff28680':(['28680'],'build -p ruff --bin ruff'),
 'ruff29748':(['29748'],'build -p ruff --bin ruff'),
 'ruffpair':(['30132','30133'],'build -p ruff --bin ruff'),
 'ty29878':(['29878'],'build -p ty --bin ty')}
select,cmd=plans[case]
edits=[next(f for k,f in fixtures.items() if k==v or (len(v)==6 and k.startswith(v))) for v in select]
slug=edits[0]['slug']
parent=edits[0]['parents'][0]
base=Path(os.environ['RUNNER_TEMP'])/'compare';base.mkdir()
source=base/'source';source.mkdir()
proj=source/'codex-rs' if case=='terminal' else source
target=base/'target'
def save(p,v):p.write_text(json.dumps(v,indent=1)+'\n')
def sha(f):
 with f.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()
def run(*args,cwd=proj,env=None,data=None,fail=True):
 p=sp.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,input=data)
 if fail and p.returncode:
  print([str(x) for x in args][:12],p.returncode,p.stderr[-3000:].decode(errors='replace'),flush=True)
  raise RuntimeError(args[0])
 return p
def git(*args,**kw):return run('git',*args,cwd=source,**kw).stdout
git('init','-q')
git('remote','add','origin','https://github.com/'+slug+'.git')
for x in edits:
 git('fetch','--quiet','--no-tags','--depth=2','origin',x['rev'])
 assert git('rev-parse',x['rev']+'^').decode().strip()==x['parents'][0]
order=[15,16] if pair==1 else [16,15]
def digest(x):return hashlib.sha256(x).hexdigest()
result=dict(case=case,pair=pair,order=order,edits=edits,parent=parent,command=cmd,archives=json.loads((wd/'digests.json').read_text()),boot=digest(Path('/proc/sys/kernel/random/boot_id').read_bytes()),cpu=re.search(r'^model name\s*:\s*(.*)$',Path('/proc/cpuinfo').read_text(),re.M)[1],arms={})
def log():save(out/'pair.json',result)
def measure(phase,argv):
 tsv=folder/(phase+'.tsv')
 start=time.monotonic()
 p=run(wd/'meter',sdk/'bin/rustc',tsv,*argv,env=env,fail=False)
 wall=time.monotonic()-start
 (folder/(phase+'.log')).write_bytes(p.stderr)
 if case.startswith('ruff') or case.startswith('ty'):
  trace=base/'cachetrace'
  if trace.exists():
   lines=[line for line in trace.read_bytes().splitlines() if b'ruff_linter' in line]
   (folder/(phase+'-cache.tsv')).write_bytes(b'\n'.join(lines))
   trace.unlink()
   save(folder/(phase+'-object-cache.json'),{str(p.relative_to(target)):sum(q.stat().st_size for q in p.rglob('*') if q.is_file()) for p in target.rglob('.ohm-checked-objects-v1') if 'ruff_linter' in str(p)})
 if p.returncode:
  print(p.stderr[-2200:].decode(errors='replace'),flush=True)
  raise RuntimeError((phase,p.returncode))
 work=int(Path(str(tsv)+'.tree').read_text().split()[0])
 units=[row.split('\t') for row in tsv.read_text().splitlines()]
 rs=[u for u in units if u[1]!='-']
 warnings=sorted(line for line in p.stderr.decode(errors='replace').splitlines() if line.startswith('warning:'))
 row=dict(tree=work,rustc=sum(int(u[3]) for u in rs),jobs=len(rs),crates=[u[1] for u in rs] if len(rs)<24 else [],seconds=wall,warning_hash=digest('\n'.join(warnings).encode()),warnings=len(warnings))
 arm['counts'][phase]=row
 print(rev,phase,row,flush=True);log()
 return p
def snapshot():
 if '--bin' in cmd:
  app=cmd.split()[-1];exe=target/'debug'/app
  probes=[['--version'],['--help']]
  if app=='ruff':probes.extend([['check','--isolated','--output-format=json','-'],['format','--isolated','-']])
  else:probes.append(['check','--help'])
  cli=[]
  for args in probes:
   p=run(exe,*args,cwd=base,data=b'import os\nx=  7\n',env=env,fail=False)
   assert p.returncode in [0,1]
   cli.append([p.returncode,digest(p.stdout),digest(p.stderr)])
  return dict(executable=sha(exe),cli=cli)
 return {}
def metadata_inventory(name):
 registry={}
 for f in target.rglob('*.rmeta'):
  if 'incremental' in f.parts or not f.stat().st_size:continue
  with f.open('rb') as inp:header=inp.read(56)
  registry[str(f.relative_to(target))]=dict(private=header[24:40].hex(),public=header[40:56].hex(),sha=sha(f))
 macros={}
 for f in target.rglob('libget_size_derive2*.so'):
  raw=f.read_bytes()
  evidence=[raw[max(0,m.start()-120):m.end()+100].hex() for m in re.finditer(b'conflicts with mutually exclusive',raw)]
  macros[str(f.relative_to(target))]=dict(sha=digest(raw),context=evidence)
 save(folder/(name+'-macros.json'),macros)
 save(folder/(name+'-all.json'),registry)
 return registry
def outputs():
 packages=json.loads(run(cargo,'metadata','--format-version=1','--no-deps','--locked','--offline',env=env).stdout)
 pkgs={p['name'] for p in packages['packages']}
 metadata={};objects={}
 for f in target.rglob('*.rmeta'):
  if not set(f.parts).intersection(pkgs) or 'incremental' in f.parts:continue
  if not f.stat().st_size:continue
  with f.open('rb') as inp:header=inp.read(56)
  metadata[str(f.relative_to(target))]=[header[40:56].hex() if header.startswith(b'rust') else None,sha(f)]
 sidecars={str(f.relative_to(target)):sha(f) for f in target.rglob('*.public-api-hash') if set(f.parts).intersection(pkgs)}
 if cmd.startswith('build'):
  for f in target.rglob('*.o'):
   if not f.parent.name.startswith('s-'):continue
   key=str(f.relative_to(target).parent.parent/f.name)
   objects[key]=sha(f)
 messages=[]
 if cmd.startswith('check'):
  p=run(*command,'--message-format=json',env=env)
  for line in p.stdout.splitlines():
   event=json.loads(line)
   if event.get('reason')=='compiler-message':messages.append(json.dumps(event,sort_keys=True))
 full=dict(metadata=metadata,sidecars=sidecars,objects=objects,messages=sorted(messages),**snapshot())
 return full
def compare(a,b):
 def diff(x,y):return sorted(k for k in set(x)|set(y) if x.get(k)!=y.get(k))
 def pub(x):return {k:v[0] for k,v in x['metadata'].items() if v[0]}
 return dict(public_count=len(pub(b)),public_diff=diff(pub(a),pub(b)),metadata_diff=diff(a['metadata'],b['metadata']),sidecar_count=len(b['sidecars']),sidecar_diff=diff(a['sidecars'],b['sidecars']),objects=len(b['objects']),object_diff=diff(a['objects'],b['objects']),messages=a['messages']==b['messages'],executable=a.get('executable')==b.get('executable'),cli=a.get('cli')==b.get('cli'))
for rev in order:
 git('checkout','-q','-f','--detach',parent)
 git('read-tree','--reset','-u',parent)
 assert not git('status','--porcelain')
 if target.exists():shutil.rmtree(target)
 folder=out/str(rev);folder.mkdir()
 sdk=wd/f'sdk{rev}';cargo=sdk/'bin/cargo'
 # Use separate Cargo stores. Keep the target, workspace and compiler paths fixed within each arm.
 env=dict(RUSTC=str(sdk/'bin/rustc'),RUSTDOC=str(sdk/'bin/rustdoc'),HOME=str(base/('home'+str(rev))),USER=os.environ['USER'],LANG='C.UTF-8',
          PATH=str(sdk/'bin')+':'+os.environ['PATH'],CARGO_HOME=str(base/f'cargo{rev}'),CARGO_TARGET_DIR=str(target),
          LD_LIBRARY_PATH=str(sdk/'lib'),CARGO_TERM_COLOR='never',CARGO_NET_RETRY='5',CARGO_BUILD_JOBS='4' if cmd.startswith('check') else '12')
 Path(env['HOME']).mkdir()
 command=[cargo,*cmd.split(),'--locked','--offline']
 version=run(cargo,'-V',env=env).stdout.decode().strip()
 assert 'ohm-1.100.0-'+str(rev) in version,version
 arm=result['arms'][str(rev)]=dict(version=version,counts={})
 print('Fetching sources',rev,flush=True)
 fetch_env={**env}

 run(cargo,'fetch','--locked','--target','x86_64-unknown-linux-gnu',env=fetch_env)
 print('Fetched',rev,flush=True)
 if case.startswith('ruff') or case.startswith('ty'):
  command+=['--message-format=json']
  (base/'cachetrace').unlink(missing_ok=True)
  if os.environ.get('TRACE_CACHE'):env['LLVM_OHM_DEBUG_OBJECT_CACHE_TRACE']=str(base/'cachetrace')
 measure('cold',command)
 if case=='uv22549':
  def capture(label):
   for f in target.glob('debug/build/uv-python-managed/*/fingerprint/*.json'):
    shutil.copyfile(f,folder/(label+'-'+f.parent.parent.name+'-'+f.name))
  capture('before')
  measure('settle',command)
  capture('after')
 measure('parent-noop',command)
 for j,x in enumerate(edits):
  if j and case in ('netrc','terminal'):
   patch=git('diff','--binary',x['parents'][0],x['rev'])
   git('apply','--index','--whitespace=nowarn','-',data=patch)
   subtree='codex-rs/terminal-detection' if case=='terminal' else 'crates/uv-netrc'
   if case=='netrc':
    # Between the two source edits uv released 0.0.48. Keep the seeded version and lockfile.
    manifest=subtree+'/Cargo.toml'
    assert git('diff','--cached','--name-only',x['rev'],'--',subtree).decode().splitlines()==[manifest]
    actual=git('show',':'+manifest)
    assert actual==git('show',parent+':'+manifest)
    original=git('show',x['rev']+':'+manifest)
    assert original.count(b'version = "0.0.48"')==1
    assert actual==original.replace(b'version = "0.0.48"',b'version = "0.0.47"')
    assert not git('diff','--cached',x['rev'],'--',subtree+'/src')
   else:
    assert not git('diff','--cached',x['rev'],'--',subtree)
   assert not git('diff')
  else:
   git('read-tree','--reset','-u',x['rev'])
   assert git('write-tree')==git('rev-parse',x['rev']+'^{tree}') and not git('diff')
  assert git('rev-parse','HEAD').decode().strip()==parent
  measure('edit'+str(j+1),command)
 measure('noop',command)
 arm['outputs']=snapshot()
 arm['bytes']=int(run('du','-sb',target).stdout.split()[0])
 if case=='stdlib':
  arm['report']={}
  for flag,args in [('quiet',['--quiet']),('always',['--color','always']),('never',['--color','never'])]:
   warn=run(*command,*args,env={**env,'COLUMNS':'72'}).stderr
   arm['report'][flag]=[digest(b'\n'.join(x for x in warn.splitlines() if b'Finished' not in x)),warn.count(b'warning'),warn.count(b'\x1b[')]
 if case.startswith('ruff') or case.startswith('ty'):env.pop('LLVM_OHM_DEBUG_OBJECT_CACHE_TRACE',None)
 if pair==1:
  warm=outputs();save(folder/'warm.json',warm)
  if case.startswith(('ruff','ty')):
   cache={}
   for root in target.rglob('.ohm-checked-objects-v1'):
    for item in root.iterdir():
     if item.is_dir():cache[str(item.relative_to(target))]=sum(1 for q in item.iterdir())
   save(folder/'object-cache.json',cache)
   files={}
   for line in Path('/proc/self/maps').read_text().splitlines():
    parts=line.split(maxsplit=5)
    if len(parts)!=6 or not parts[5].startswith('/'):continue
    f=Path(parts[5])
    if not f.is_file():continue
    meta=f.stat();device=tuple(int(t,16) for t in parts[3].split(':'))
    files[f.name]=[int(parts[4])==meta.st_ino,device==(os.major(meta.st_dev),os.minor(meta.st_dev))]
   save(folder/'images.json',files)
  original=metadata_inventory('warm')
  pkgs={p['name'] for p in json.loads(run(cargo,'metadata','--format-version=1','--no-deps','--locked','--offline',env=env).stdout)['packages']}
  # Rebuild the full workspace from source with identical external dependencies.
  build=target/('fast-build' if 'fast-build' in cmd else 'debug')/'build'
  assert build.is_dir() and warm['metadata']
  cleared=[]
  markers=[f for f in build.glob('*/*/fingerprint/terminal-hash-*') if f.relative_to(build).parts[0] in pkgs]
  # A successful check can create a marker for a future compile. Only edited
  # terminal packages have actually been recompiled with that strategy.
  if case not in ('netrc','stdlib','terminal'):
   markers=[]
  for f in markers:assert f.is_file() and f.stat().st_size==0
  arm['markers']=[str(f.relative_to(target)) for f in markers]
  staged=base/'prior-state'
  target.rename(staged)
  build.mkdir(parents=True)
  for child in (staged/build.relative_to(target)).iterdir():
   if child.name in pkgs:
    cleared.append(child.name)
   elif child.is_dir() and not child.is_symlink():
    child.rename(build/child.name)
  shutil.rmtree(staged)
  assert not list(target.rglob('incremental'))
  assert not list(target.rglob('.ohm-checked-objects-v1'))
  assert not any((build/name).exists() for name in pkgs)
  arm['independent']=True
  for f in markers:
   f.parent.mkdir(parents=True,exist_ok=True)
   f.touch()
  deps=metadata_inventory('retained')
  assert not set(warm['metadata']).intersection(deps)
  assert not any((target/f).exists() for f in warm['sidecars'])
  assert deps and all(original[f]==v for f,v in deps.items())
  print('Removed workspace packages',len(cleared),'Retained dependency metadata files',len(deps))
  p=run(*command,env=env)
  (folder/'clean-workspace.log').write_bytes(p.stderr)
  fresh=outputs();save(folder/'fresh.json',fresh)
  rebuilt=metadata_inventory('fresh')
  assert all(rebuilt.get(f)==v for f,v in deps.items())
  arm['retained']=len(deps);arm['cleared']=sorted(cleared)
  arm['fresh']=compare(warm,fresh)
  log()
  # Rebuild the registry too, to distinguish dependency changes from workspace changes.
  shutil.rmtree(target)
  p=run(*command,env=env)
  (folder/'clean-all.log').write_bytes(p.stderr)
  complete=outputs();save(folder/'clean.json',complete)
  full=metadata_inventory('clean')
  arm['full_clean']=compare(warm,complete)
  arm['registry_change']=[f for f in deps if f not in full or deps[f]['public']!=full[f]['public']]
  assert arm['full_clean']['messages'] and arm['full_clean']['cli']
  if case in ('stdlib','netrc','terminal'):
   shutil.rmtree(target)
   run(*command,env=env)
   second=outputs();save(folder/'clean2.json',second)
   metadata_inventory('clean2')
   arm['cold_repeat']=compare(complete,second)
  print('fresh',rev,str(arm['fresh'])[:490],flush=True)
 log()
assert result['arms']['15']['outputs'].get('cli')==result['arms']['16']['outputs'].get('cli')
for r in result['arms'].values():
 assert not r['counts']['noop']['jobs'] and not r['counts']['parent-noop']['jobs']
 if pair==1:
  delta=r['fresh']
  assert delta['cli'] and delta['messages'] and not delta['public_diff'] and not delta['sidecar_diff'],str(delta)[:480]
  if case in ('uv22549','serc2427'):assert delta['public_count']>0
result['completed']=True;log()

