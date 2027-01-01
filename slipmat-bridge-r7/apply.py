"""Add the optional diagnostic path to an unmodified Slipmat r27 source tree."""
import pathlib, shutil, sys
here = pathlib.Path(__file__).resolve().parent
root = pathlib.Path(sys.argv[1])
player = root / 'crates/slipmat-core/src/player'
daemon = root / 'crates/slipmatd/src/main.rs'
def insert(path, marker, text):
    old = path.read_text()
    if old.count(marker) != 1 or text in old:
        raise RuntimeError(f'Unexpected or previously patched file: {path}')
    path.write_text(old.replace(marker, marker + text, 1))
for name in ('blood_pipe.rs', 'blood_probe.rs'):
    if (player / name).exists():
        raise RuntimeError(f'Refusing to overwrite {player / name}')
    shutil.copyfile(here / name, player / name)
insert(player / 'mod.rs', 'pub mod protocol;\n',
       '#[cfg(target_os = "linux")]\npub mod blood_pipe;\n#[cfg(target_os = "linux")]\npub mod blood_probe;\n')
insert(daemon, 'fn main() -> Result<()> {\n', '''    #[cfg(target_os = "linux")]
    if std::env::args_os().nth(1).as_deref() == Some(std::ffi::OsStr::new("--blood-browser-check")) {
        let executable = std::env::args_os().nth(2).context("supply the Blood browser executable")?;
        anyhow::ensure!(std::env::args_os().len() == 3, "expected exactly one browser executable");
        let report = slipmat_core::player::blood_probe::probe(std::path::Path::new(&executable))
            .context("probing the isolated Blood browser")?;
        println!("{}", serde_json::to_string_pretty(&report)?);
        return Ok(());
    }

''')
print('Applied isolated Blood diagnostic to Slipmat; normal daemon path unchanged')
