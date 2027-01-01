"""Apply R23 to pinned upstream. R14 PCM is known-good; R18 failed to build."""
from pathlib import Path
import sys,subprocess
root=Path(sys.argv[1]).resolve()
here=Path(__file__).resolve().parent
r14=here.parent/'browser-media-r6'/'apply.py'
# Execute only the prior known-good R14 patch, not the failed R18 extension.
source=r14.read_text().split('# R18: add the actual standard MediaEncryptedEvent',1)[0]
assert 'Blood.mediaAck' in source
exec(compile(source,str(r14),'exec'),{'__file__':str(r14),'__name__':'__main__'})
web=root/'pkg/engine/web';idl=root/'tools/idl';app=root/'pkg/app'
def replace(path,a,b):
    s=path.read_text()
    assert s.count(a)==1,(path,a,s.count(a))
    path.write_text(s.replace(a,b,1))
(web/'native_mse.blood').write_text((here/'native_mse.blood').read_text())
(idl/'mse.idl').write_text((here/'mse.idl').read_text())
replace(idl/'fileapi.idl','static DOMString createObjectURL(Blob obj);','static DOMString createObjectURL(Blob obj);\n  static DOMString createObjectURL(MediaSource source);')
replace(web/'html_media.blood','rt.new_object_with(js.NULL, js.CLASS_OBJECT, 10)','rt.new_object_with(js.NULL, js.CLASS_OBJECT, 21)')
replace(web/'html_media.blood','    nm_set(mut rt,obj,9,0)\n    true','    nm_set(mut rt,obj,9,0)\n    for i in 10u32..21u32 { rt.set_hidden(obj,i,js.UNDEFINED) }\n    for i in [13u32,14u32,15u32,16u32,18u32,20u32] { nm_set(mut rt,obj,i,0) }\n    true')
replace(web/'html_media.blood','pub fn HTMLMediaElement_load(mut rt: js.Runtime, this: base.NodeId) {','''pub fn HTMLMediaElement_load(mut rt: js.Runtime, this: base.NodeId) {
    if mse_attach(mut rt,this) { return }
    let mse = mse_root(rt)
    if mse.is_object() && rt.hidden(mse,10).is_object() {
        nm_set(mut rt,mse,20,0)
        for i in 10u32..20u32 { rt.set_hidden(mse,i,js.UNDEFINED) }
    }''')
replace(web/'blob_url.blood','pub fn URL_revoke_object_url(mut rt: js.Runtime, url: str) {','''pub fn URL_revoke_object_url(mut rt: js.Runtime, url: str) {
    mse_revoke_url(mut rt,url)''')
replace(app/'cdp_commands.blood','            "Blood.getJitStats" => {',r'''            "Blood.mseEnable" => {
                if c.home != 0 { fail cdp_params("Native MSE requires top frame") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No MSE heap") }
                let ok = web.native_mse_enable(mut p.runtimes[heap.ix])
                p.close_heap(heap)
                if !ok { fail cdp_params("Native MSE requires an opted-in blank page") }
                .Some("{}")
            }
            "Blood.mseTake" => {
                if c.home != 0 { fail cdp_params("Native MSE requires top frame") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No MSE heap") }
                let result = web.native_mse_take(mut p.runtimes[heap.ix])
                p.close_heap(heap)
                if result is .Some(r) {
                    .Some("{\"generation\":${r.generation},\"serial\":${r.serial},\"op\":${q(r.op)},\"data\":${q(r.data)}}")
                } else { .Some("{}") }
            }
            "Blood.mseAck" => {
                if c.home != 0 { fail cdp_params("Native MSE requires top frame") }
                let g = j_num(v,"generation",-1.0)
                let s = j_num(v,"serial",-1.0)
                if !g.is_finite() || !s.is_finite() || g < 1.0 || s < 1.0 || g > 9007199254740991.0 || s > 9007199254740991.0 ||
                    g.floor() != g || s.floor() != s { fail cdp_params("Invalid MSE acknowledgment") }
                let wav = j_str(v,"wav")
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No MSE heap") }
                let ok = web.native_mse_ack(mut p.runtimes[heap.ix],g.to_u64(),s.to_u64(),j_bool(v,"ok",false),wav)
                p.close_heap(heap)
                if !ok { fail cdp_params("Stale or invalid MSE acknowledgment") }
                .Some("{}")
            }
            "Blood.getJitStats" => {''')
subprocess.run([sys.executable,str(idl/'gen.py')],check=True)
print('Applied R23 bounded clear AAC MSE binding atop R14')
