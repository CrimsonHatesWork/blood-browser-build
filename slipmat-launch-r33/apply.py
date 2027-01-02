"""Merge the existing local PCM bridge into R29 without changing EME/MSE."""
from pathlib import Path
import ast,sys,subprocess
root=Path(sys.argv[1]).resolve()
here=Path(__file__).resolve().parent
subprocess.run([sys.executable,str(here.parent/'native-playback-r29/apply.py'),str(root)],check=True)
web=root/'pkg/engine/web'
app=root/'pkg/app'
legacy=here.parent/'browser-media-r6'
def replace(p,a,b):
    s=p.read_text()
    if s.count(a)!=1:raise RuntimeError((p,a,s.count(a)))
    p.write_text(s.replace(a,b,1))
replace(web/'html_state.blood','    pub native_eme_probe: u64 = 0','    pub native_eme_probe: u64 = 0\n    pub native_media_probe: u64 = 0')
# The opt-in modes must never share a document/element.
replace(web/'native_eme.blood','rt.host.html_api.native_eme_probe != 0 || rt.serial == 0','rt.host.html_api.native_eme_probe != 0 || rt.host.html_api.native_media_probe != 0 || rt.serial == 0')
s=(legacy/'native_media.blood').read_text().replace('rt.host.html_api.native_media_probe != 0 || rt.serial == 0','rt.host.html_api.native_media_probe != 0 || rt.host.html_api.native_eme_probe != 0 || rt.serial == 0')
(web/'native_media.blood').write_text(s)
p=web/'html_media.blood'
replace(p,'if rt.host.html_api.media[i].duration.is_finite() { 1 } else { 0 }','if native_media_state(rt,i) > 0 && native_media_state(rt,i) < 5 { 4 } else if rt.host.html_api.media[i].duration.is_finite() { 1 } else { 0 }')
replace(p,'{ r29_seeking(mut rt,this) }','{ if r29_for(mut rt,this).is_object() { return r29_seeking(mut rt,this) };let i = media_ix(mut rt.host,this);native_media_op(rt,i) == 4 }')
replace(p,'{ r29_ended(mut rt,this) }','{ if r29_for(mut rt,this).is_object() { return r29_ended(mut rt,this) };let i = media_ix(mut rt.host,this);native_media_state(rt,i) == 4 }')
replace(p,'{ r29_paused(mut rt,this) }','{ if r29_for(mut rt,this).is_object() { return r29_paused(mut rt,this) };let i = media_ix(mut rt.host,this);native_media_state(rt,i) != 2 }')
replace(p,'{ r29_pause(mut rt,this) }','{ if r29_for(mut rt,this).is_object() { r29_pause(mut rt,this);return };let i = media_ix(mut rt.host,this);native_media_pause(mut rt,i) }')
replace(p,'{ r29_play(mut rt,this)? }','{ if r29_for(mut rt,this).is_object() { return r29_play(mut rt,this)? };let i = media_ix(mut rt.host,this);native_media_play(mut rt,i)? }')
replace(p,'    HTMLMediaElement_set_current_time(mut rt, this, 0.0)\n    media_request(mut rt.host, this)','    let i = media_ix(mut rt.host,this)\n    rt.host.html_api.media[i].time = 0.0\n    media_request(mut rt.host,this)\n    native_media_reset(mut rt,i)')
replace(p,'    rt.host.html_api.media[i].time = value','    if !native_media_seek(mut rt,i,value) { rt.host.html_api.media[i].time = value }')
# Reuse the exact existing clear bridge transport, excluding R18's old EME names.
tree=ast.parse((legacy/'apply.py').read_text())
blocks=[v.value for v in ast.walk(tree) if isinstance(v,ast.Constant) and isinstance(v.value,str) and '"Blood.mediaEnable" =>' in v.value]
assert len(blocks)==1
replace(app/'cdp_commands.blood','            "Blood.getJitStats" => {',blocks[0])
subprocess.run([sys.executable,str(root/'tools/idl/gen.py')],check=True)
print("Applied R33 opt-in clear PCM bridge alongside R29")
