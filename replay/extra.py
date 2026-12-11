from pathlib import Path
import os,json,tempfile,subprocess
d=Path.cwd()
sdk=Path(os.environ['SDK'])
clippy=sdk/'bin'
env={k:v for k,v in os.environ.items() if not k.startswith(('RUST','CARGO','VALGRIND','LD_'))}
env.update(PATH=f"{sdk}/bin:{clippy}:"+env['PATH'],LD_LIBRARY_PATH=str(sdk/'lib'),CARGO_HOME=str(d/'cli-probe-home'),CARGO_NET_OFFLINE='true',CARGO_TERM_COLOR='never')
results=[]
with tempfile.TemporaryDirectory(dir=d) as tmp:
    project=Path(tmp)
    (project/'Cargo.toml').write_text("[package]\nname='fmt'\nversion='0.1.0'\nedition='2021'\n[lib]\npath='lib.rs'\n")
    lib=project/'lib.rs'
    def check(name,args,invalid=False,flags=None):
        lib.write_text('pub fn answer() -> u8 { "not an integer" }\n' if invalid else 'pub fn answer() -> u8 { 7 }\n')
        e={**env,'CARGO_TARGET_DIR':str(project/name)}
        if flags is not None:e['RUSTFLAGS']=flags
        p=subprocess.run(args,cwd=project,env=e,capture_output=True,timeout=30)
        results.append(dict(label=name,argv=args,rustflags=flags,invalid=invalid,exit=p.returncode,output=p.stdout.decode('utf-8','replace')[:580],errors=p.stderr.decode('utf-8','replace')[:800]))
    bad=os.fsdecode(b'fixture-\xff.toml')
    check('base-error',['cargo','clippy','--offline','--lib'],True)
    check('clippy73',['cargo','clippy','--offline','--lib','--','-L','--help'],True)
    check('valid',['cargo','clippy','--offline','--lib'])
print(json.dumps(results))
