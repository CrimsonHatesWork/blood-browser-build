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
elif variant=='state':
    source=(pathlib.Path(__file__).resolve().parent.parent/'browser-media-r6/native_media.blood').read_text()
    declaration=source[source.index('pub struct NativeMediaBridge {'):source.index('\npub fn native_media_enable')]
    (web/'native_media.blood').write_text('namespace web\n\n'+declaration+'\n')
    replacement=needle+'\n    pub native_media: NativeMediaBridge = NativeMediaBridge {}'
else:
    raise ValueError(variant)
path.write_text(s.replace(needle,replacement,1))
print('Isolated compiler variant:',variant)
