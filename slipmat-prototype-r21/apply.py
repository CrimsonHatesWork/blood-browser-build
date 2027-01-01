"""Apply to Slipmat r27 source with R7 transport already applied."""
from pathlib import Path
import sys,shutil
here=Path(__file__).resolve().parent
root=Path(sys.argv[1]); core=root/'crates/slipmat-core'; player=core/'src/player'; daemon=root/'crates/slipmatd/src'
def replace(path,old,new):
    s=path.read_text(); assert s.count(old)==1, str(path);path.write_text(s.replace(old,new,1))
assert (player/'blood_probe.rs').is_file()
for name,dest in [('blood_fixture.rs',player/'blood_fixture.rs'),('daemon_fixture.rs',daemon/'blood_fixture.rs')]:
    assert not dest.exists(); shutil.copyfile(here/name,dest)
bridge=player/'blood_media';bridge.mkdir()
for src,dest in [('lib.rs','mod.rs'),('events.rs','events.rs')]:
    shutil.copyfile(here.parent/'rust-blood-bridge/src'/src,bridge/dest)
replace(player/'mod.rs','pub mod blood_probe;','pub mod blood_probe;\n#[cfg(target_os = "linux")]\npub mod blood_fixture;\n#[cfg(target_os = "linux")]\nmod blood_media;')
replace(core/'Cargo.toml','libc = "0.2"','libc = "0.2"\nbase64 = "0.22"')
replace(daemon/'main.rs','mod bus;','#[cfg(target_os = "linux")]\nmod blood_fixture;\nmod bus;')
replace(daemon/'main.rs','fn main() -> Result<()> {','fn main() -> Result<()> {\n    #[cfg(target_os = "linux")]\n    if std::env::args_os().nth(1).as_deref() == Some(std::ffi::OsStr::new("--blood-prototype")) {\n        return blood_fixture::run();\n    }')
