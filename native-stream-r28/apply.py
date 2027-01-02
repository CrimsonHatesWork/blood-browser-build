"""R28 builds atop the isolated R27 EME patch, not the failed R23 MSE build."""
from pathlib import Path
import subprocess,sys
root=Path(sys.argv[1]).resolve()
here=Path(__file__).resolve().parent
subprocess.run([sys.executable,str(here.parent/'native-eme-r27/apply.py'),str(root)],check=True)
web=root/'pkg/engine/web'
idl=root/'tools/idl'
app=root/'pkg/app'
def replace(p,a,b):
    s=p.read_text()
    if s.count(a)!=1:raise RuntimeError((p,a,s.count(a)))
    p.write_text(s.replace(a,b,1))
(web/'r28_mse.blood').write_text((here/'mse.blood').read_text())
(idl/'mse.idl').write_text((here/'mse.idl').read_text())
replace(web/'native_eme.blood','rt.new_object_with(js.NULL,js.CLASS_OBJECT,18)','rt.new_object_with(js.NULL,js.CLASS_OBJECT,33)')
replace(web/'native_eme.blood','    for i in 0u32..18u32 { rt.set_hidden(o,i,js.UNDEFINED) }','    for i in 0u32..33u32 { rt.set_hidden(o,i,js.UNDEFINED) }\n    for i in [18u32,23u32,24u32,25u32,26u32,27u32,29u32,30u32,31u32,32u32] { eme_set(mut rt,o,i,0) }')
replace(idl/'fileapi.idl','static DOMString createObjectURL(Blob obj);','static DOMString createObjectURL(Blob obj);\n  static DOMString createObjectURL(MediaSource source);')
replace(web/'html_media.blood','pub fn HTMLMediaElement_load(mut rt: js.Runtime, this: base.NodeId) {','pub fn HTMLMediaElement_load(mut rt: js.Runtime, this: base.NodeId) {\n    if r28_attach(mut rt,this) { return }')
replace(web/'blob_url.blood','pub fn URL_revoke_object_url(mut rt: js.Runtime, url: str) {','pub fn URL_revoke_object_url(mut rt: js.Runtime, url: str) {\n    r28_revoke(mut rt,url)')
replace(app/'cdp_commands.blood','            "Blood.getJitStats" => {',r'''            "Blood.streamEnable" => {
                if c.home != 0 { fail cdp_params("Stream requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                if !epoch.is_finite() || epoch < 1.0 || epoch > 9007199254740991.0 || epoch.floor() != epoch { fail cdp_params("Invalid epoch") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No stream heap") }
                let ok = web.native_stream_enable(mut p.runtimes[heap.ix],epoch.to_u64())
                p.close_heap(heap)
                if !ok { fail cdp_params("Invalid stream enable") }
                .Some("{}")
            }
            "Blood.streamTake" => {
                if c.home != 0 { fail cdp_params("Stream requires top frame") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No stream heap") }
                let result = web.native_stream_take(mut p.runtimes[heap.ix])
                p.close_heap(heap)
                if result is .Some(r) {
                    let data = r.data.clone()
                    .Some("{\"epoch\":${r.epoch},\"serial\":${r.serial},\"op\":${q(r.op)},\"data\":${q(data)},\"accepted\":${r.accepted}}")
                } else { .Some("{}") }
            }
            "Blood.streamAck" => {
                if c.home != 0 { fail cdp_params("Stream requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                let serial = j_num(v,"serial",-1.0)
                let accepted = j_num(v,"accepted",-1.0)
                let frames = j_num(v,"frames",-1.0)
                if !epoch.is_finite() || !serial.is_finite() || epoch < 1.0 || serial < 1.0 || epoch > 9007199254740991.0 || serial > 9007199254740991.0 || epoch.floor() != epoch || serial.floor() != serial || !accepted.is_finite() || !frames.is_finite() || accepted < 0.0 || accepted > 65536.0 || frames < 0.0 || frames > 60000.0 || accepted.floor() != accepted || frames.floor() != frames { fail cdp_params("Invalid stream acknowledgment") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No stream heap") }
                let ok = web.native_stream_ack(mut p.runtimes[heap.ix],epoch.to_u64(),serial.to_u64(),j_bool(v,"ok",false),accepted.to_u64(),frames.to_u64())
                p.close_heap(heap)
                if !ok { fail cdp_params("Stale or invalid stream acknowledgment") }
                .Some("{}")
            }
            "Blood.getJitStats" => {''')
subprocess.run([sys.executable,str(idl/'gen.py')],check=True)
print("Applied R28 native encrypted MSE transport atop R27")
