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
    import ast
    apply=(pathlib.Path(__file__).resolve().parent.parent/'browser-media-r6/apply.py').read_text()
    line=next(l for l in apply.splitlines() if l.startswith("edit(web/'html_state.blood'"))
    args=ast.parse(line).body[0].value.args
    [(old,replacement)]=ast.literal_eval(args[1])
    assert old==needle
else:
    raise ValueError(variant)
path.write_text(s.replace(needle,replacement,1))
print('Isolated compiler variant:',variant)
