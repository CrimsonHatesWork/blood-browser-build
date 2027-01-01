"""Isolate type-layout changes from actual media functionality."""
import pathlib
import sys
root=pathlib.Path(sys.argv[1])
variant=sys.argv[2]
web=root/'pkg/engine/web'
path=web/'html_state.blood'
s=path.read_text()
needle='pub struct HtmlState {'
assert s.count(needle)==1
if variant=='scalar':
    replacement=needle+'\n    pub native_media_probe: u64 = 0'
elif variant=='flat':
    replacement=needle+'\n    pub native_media_enabled: bool = false\n    pub native_media_opens: u64 = 0\n    pub native_media_ix: u32 = NO_SLOT\n    pub native_media_generation: u64 = 0\n    pub native_media_serial: u64 = 0\n    pub native_media_op: str = ""\n    pub native_media_outgoing: bool = false\n    pub native_media_bytes: Vec<u8> = []\n    pub native_media_target: f64 = 0.0\n    pub native_media_state: u32 = 0\n    pub native_media_wait: Option<js.Root> = .None'
else:
    raise ValueError(variant)
path.write_text(s.replace(needle,replacement,1))
print('Isolated compiler variant:',variant)
