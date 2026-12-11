from pathlib import Path
import json,os,hashlib,subprocess,tempfile
d=Path.cwd()
sdk=Path(os.environ['SDK'])
clippy=sdk/'bin'
env={k:v for k,v in os.environ.items() if not k.startswith(('RUST','CARGO','VALGRIND','LD_'))}
env.update(PATH=f"{sdk}/bin:{clippy}:"+env['PATH'],LD_LIBRARY_PATH=str(sdk/'lib'),CARGO_HOME=str(d/'cli-probe-home'),CARGO_NET_OFFLINE='true',CARGO_TERM_COLOR='never')
def run(p,args,target='target'):
    r=subprocess.run([str(sdk/'bin/cargo')]+args,cwd=p,capture_output=True,text=True,timeout=40,env={**env,'CARGO_TARGET_DIR':str(p/target)})
    return dict(argv=args,exit=r.returncode,stdout=r.stdout[:1000],stderr=r.stderr[:1300],target=target)
out={'version':run(d,['-V'])['stdout'],'clippy':run(d,['clippy','--version']),'rustfmt':run(d,['fmt','--version']),'cases':[]}
assert ('1.100.0-'+os.environ['REV']) in out['version']
def project(p):
    (p/'Cargo.toml').write_text("[package]\nname='fixture'\nversion='0.1.0'\nedition='2021'\n[lib]\npath='lib.rs'\n")
    return p/'lib.rs'
with tempfile.TemporaryDirectory(dir=d) as tmp:
    for label,args in [('normal',[]),('flag-value',['--','--config-path','--check']),('boundary',['--','--'])]:
        path=Path(tmp)/label;path.mkdir()
        lib=project(path)
        if label=='flag-value':(path/'--check').write_text('max_width = 100\n')
        for iteration in range(2):
            original='pub fn example(){}\n';lib.write_text(original)
            x=run(path,['fmt','--check']+args)
            out['cases'].append(dict(kind=label,source=original,after=lib.read_text(),modified=lib.read_text()!=original,**x))
    path=Path(tmp)/'lint';path.mkdir()
    lib=project(path)
    lib.write_text('pub fn answer() -> u8 { return 7; }\n')
    args=['clippy','--offline','--lib','--','@lint.flags']
    for label,lvl,target in [('allow','A','target'),('warm deny','D','target'),('clean deny','D','fresh')]:
        (path/'lint.flags').write_text('-'+lvl+'clippy::needless_return\n')
        out['cases'].append(dict(kind=label,**run(path,args,target)))
print(json.dumps(out))

