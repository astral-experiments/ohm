"""CI probes for the release SDK. All inputs are temporary copies."""
from pathlib import Path
import os,shutil,sys,subprocess,json
here=Path(__file__).resolve().parent
out=Path.cwd()/'results'
out.mkdir(exist_ok=True)
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
def probe(rev):
 work=Path(os.environ['RUNNER_TEMP'])/('probe'+str(rev))
 work.mkdir()
 env=dict(os.environ,SDK=str(Path.cwd()/f'sdk{rev}'),REV=str(rev))
 def call(name):
  p=subprocess.run([sys.executable,here/(name+'.py')],env=env,cwd=work,capture_output=True,timeout=250)
  if p.returncode:raise RuntimeError((p.stderr[-1600:],p.stdout[-500:]))
  (out/f'{name}-{rev}.json').write_bytes(p.stdout)
  return json.loads(p.stdout)
 cases=call('cli')['cases'];cl=call('extra');paths=call('fresh')
 assert all(x['exit']==1 and not x['modified'] for x in cases[:2])
 assert cases[6]['exit']==0 and cases[8]['exit']==101
 assert cl[0]['exit']==101 and cl[2]['exit']==0
 assert [x['exit'] for x in paths['300']][::2]==[0,101]
 result={'fmt49':all(x['exit']==1 and not x['modified'] for x in cases[2:4]),
         'fmt51':all(x['exit']==1 and not x['modified'] for x in cases[4:6]),
         'clippy68':cases[7]['exit']==101 and 'return' in cases[7]['stderr'],
         'clippy73':cl[1]['exit']==101 and 'E0308' in cl[1]['errors'],
         'cargo300':paths['300'][1]['exit']==101}
 for k,v in dict.fromkeys(['312','313','316','317','427','357']).items():
  a=paths[k]
  assert all(x['exit']==0 for x in a)
  data=[x.get('printed',x['stdout'].strip()) for x in a]
  assert data[0]!=data[-1] and data[-1]=={'357':'true','313':'missing'}.get(k,'19'),data
  result['cargo'+k]=all(y==data[-1] for y in data[1:-1])
 print(rev,result,flush=True)
 save(out/f'fixes-{rev}.json',result)
 return result
a=probe(15);b=probe(16)
assert len(a)==len(b)==11
assert all(b.values()),b
root=Path(os.environ['RUNNER_TEMP'])/'incremental'
root.mkdir()
for n in ('consumer.rs','dep.rs','fields.rs'):shutil.copy(here/n,root/n)
compiler=Path.cwd()/'sdk16/bin/rustc'
# Mirror the compiler's own two run-make tests, including their internal query assertions.
def rust(*args,err=None,**kwargs):
 env=dict(os.environ,RUSTC_BOOTSTRAP='1',**kwargs)
 v=subprocess.run([compiler,*args],cwd=root,env=env,capture_output=True,timeout=60)
 if err:
  assert v.returncode and err in v.stderr.decode(),(args,v.stderr[-1350:])
  return v.stderr.decode()
 assert not v.returncode,(args,v.stderr[-1350:])
 return v.stdout
def field(cache,*flags,err=None):
 rust('fields.rs','--edition=2024','--crate-type=lib','--emit=metadata','-Cmetadata=fixed','-Zohm-shared-stages','-Zpublic-api-hash','-Zincremental-verify-ich','-Zquery-dep-graph','-Cincremental='+cache,*['--cfg='+f for f in flags],CARGO_PKG_NAME='fields',err=err)
 return (root/'libfields.rmeta').read_bytes() if err is None else None
field('record')
field('record','renamed','reuse')
assert field('record','renamed','swapped','moved')==field('record-fresh','renamed','swapped')
field('record','renamed','swapped','hidden',err='E0616')
field('record-fresh','renamed','swapped','removed',err='E0609')
def check(src,cache='warm'):
 (root/'dep.rs').write_text(src)
 rust('dep.rs','--edition=2024','-Zpublic-api-hash','-Cincremental='+cache,'--emit=metadata')
 h=rust('libdep.rmeta','-Zls=public_hash')
 assert h.strip()
 return h
def reader(cache='reader',err=None):
 return rust('consumer.rs','--edition=2024','--extern','dep=libdep.rmeta','--emit=metadata','-Cincremental='+cache,'-Zpublic-api-hash','-Zincremental-verify-ich','-Zquery-dep-graph','-Zdump-dep-graph',RUST_DEP_GRAPH='reader-graph',err=err)
def shared(emit):
 rust('consumer.rs','--edition=2024','--crate-type=rlib','--extern','dep=libdep.rmeta','--emit='+emit,'-Cincremental=shared','-Cmetadata=fixed','-Zpublic-api-hash','-Zohm-shared-stages','-Zno-codegen','-Zincremental-verify-ich',CARGO_PKG_NAME='consumer')
s=(root/'dep.rs').read_text();before=check(s)
reader();shared('link')
edited=s.replace('match discover(1)','discover(1)').replace('    {\n        Ok(n) => n,\n        Err(()) => return 0,\n    };','        .unwrap_or_default();')
assert 'unwrap_or_default' in edited
assert check(edited)==before
c=root/'consumer.rs'
c.write_text(c.read_text().replace('N > 0','N != 0').replace('require_send(dep::get());','let fut = dep::get(); require_send(fut);'))
shared('metadata');reader()
graph=(root/'reader-graph.txt').read_text().splitlines()
for q in ['mir_coroutine_runtime_info','mir_coroutine_witnesses']:
 assert q+' -> external_definition_span_input' in graph
assert check(edited,'fresh')==before
assert check(edited.replace('discover(1)','discover(2)'))!=before
assert check(edited.replace('        .await','    .await'))!=before
assert check(s)==before
changed=edited.replace('sync::Arc','rc::Rc')
assert check(changed)!=before
msg='cannot be sent between threads safely'
warm=reader(err=msg)
assert check(changed,'fresh-error')!=before
fresh=reader('fresh-reader',err=msg)
(out/'send-warm.txt').write_text(warm);(out/'send-fresh.txt').write_text(fresh)
assert warm==fresh
save(out/'probes.json',dict(control=a,candidate=b,fields=True,shared=True,graph=True,negative=True,diagnostics=True))
print('Both compiler probes passed. Warm and fresh diagnostics match.')

