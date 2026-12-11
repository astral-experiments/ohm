from pathlib import Path
import os,json,tempfile,subprocess,hashlib
d=Path.cwd()
sdk=Path(os.environ['SDK'])
clippy=sdk/'bin'
env={k:v for k,v in os.environ.items() if not k.startswith(('RUST','CARGO','VALGRIND','LD_'))}
env.update(PATH=f"{sdk}/bin:{clippy}:"+env['PATH'],LD_LIBRARY_PATH=str(sdk/'lib'),CARGO_HOME=str(d/'cli-probe-home'),CARGO_NET_OFFLINE='true',CARGO_TERM_COLOR='never')
results={}
def run(args,stage,extra=None):
    t=app/stage
    p=subprocess.run(args,cwd=app,env={**env,'CARGO_TARGET_DIR':str(t),**(extra or {})},capture_output=True,timeout=20)
    row=dict(args=args,target=stage,exit=p.returncode,stdout=p.stdout.decode('utf-8','replace')[:120],stderr=p.stderr.decode('utf-8','replace')[:540])
    results.setdefault(key,[]).append(row)
    return row
def touch(p,text):
    p.write_text(text)
    os.utime(p, (1609459200,1609459200))
def setup(base,binary=True):
    global app
    root=base/key;root.mkdir()
    app=root/'app';app.mkdir()
    (app/'Cargo.toml').write_text("[package]\nname='fixture'\nversion='0.1.0'\nedition='2021'\n")
    (app/'src').mkdir()
    if binary:(app/'src/main.rs').write_text('fn main(){println!("{}",env!("READ_RESULT"));}\n')
    return root
with tempfile.TemporaryDirectory(dir=d) as tmp:
    for key in ('312','313','316','317','427'):
        root=setup(Path(tmp))
        first,second=root/'first',root/'second'
        for x,val in [(first,'17'),(second,'19')]:
            x.mkdir()
            touch(x/'value',val)
            os.utime(x,(1609459200,1609459200))
        route=root/'route'
        if key=='427':first.rename(route)
        elif key=='313':
            route.mkdir();(route/'value').symlink_to(first/'value')
        elif key=='312':route.symlink_to(first/'value')
        elif key=='317':route.symlink_to(first)
        elif key=='316':pass
        observed='../route' if key in ['312','316'] else '../route/value'
        watched='../route' if key in ['427','313'] else observed
        (app/'build.rs').write_text('fn main(){println!("cargo:rerun-if-changed='+watched+'");let text=std::fs::read_to_string("'+observed+'").unwrap_or("missing".to_string()); println!("cargo:rustc-env=READ_RESULT={}",text);}\n')
        run(['cargo','run','-q'],'target')
        if key=='427':route.rename(root/'moved');second.rename(route)
        elif key=='313':(first/'value').rename(first/'old')
        elif key=='316':touch(route,'19')
        else:
            new=root/'new'
            new.symlink_to(second/'value' if key=='312' else second)
            new.replace(route)
        run(['cargo','run','-q'],'target')
        run(['cargo','run','-q'],'target')
        run(['cargo','run','-q'],'fresh')
    key='357'
    setup(Path(tmp))
    (app/'src/main.rs').write_text('fn main(){println!("{}",cfg!(revise));}\n')
    for flag,stage in [('initial','target'),('revise','target'),('revise','fresh')]:
        touch(app/'flags','--cfg='+flag+'\n')
        row=run(['cargo','rustc','-q','--','@flags'],stage)
        if row['exit']==0:row['printed']=subprocess.check_output([app/stage/'debug/fixture'],cwd=app,text=True).strip()
    for key in ['300','304']:
        setup(Path(tmp),False)
        (app/'src/lib.rs').write_text('pub fn many(a:i32,b:i32,c:i32)->i32{a+b+c}\n')
        conf=app if key=='300' else app/os.fsdecode(b'conf-\xff')
        conf.mkdir(exist_ok=True)
        ext={} if key=='300' else {'CLIPPY_CONF_DIR':str(conf)}
        args=['cargo','clippy','--lib','--','-Dclippy::too_many_arguments']
        if key=='304':
            alias=app/'conf-�';alias.mkdir();(alias/'clippy.toml').write_text('too-many-arguments-threshold = 8\n')
            (conf/'clippy.toml').write_text('too-many-arguments-threshold = 8\n')
        run(args,'target',ext)
        (conf/'clippy.toml').write_text('too-many-arguments-threshold = 1\n')
        run(args,'target',ext)
        run(args,'fresh',ext)
print(json.dumps(results))
