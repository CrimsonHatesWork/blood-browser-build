"""Apply the native EME control plane to pristine pinned Blood."""
from pathlib import Path
import sys,subprocess
root=Path(sys.argv[1]).resolve()
here=Path(__file__).resolve().parent
web=root/'pkg/engine/web'
app=root/'pkg/app'
def replace(path,a,b):
    s=path.read_text()
    if s.count(a)!=1:raise RuntimeError((path,a,s.count(a)))
    path.write_text(s.replace(a,b,1))
(web/'native_eme.blood').write_text((here/'native_eme.blood').read_text())
(root/'tools/idl/eme.idl').write_text((here/'eme.idl').read_text())
replace(web/'html_state.blood','pub struct HtmlState {','pub struct HtmlState {\n    pub native_eme_probe: u64 = 0')
replace(web/'nav_media.blood','    fail win_error(mut rt, "NotSupportedError", "Unsupported keySystem or supportedConfigurations.")','    eme_access(mut rt,system,configurations)?')
replace(web/'doc_legacy.blood','''pub fn HTMLMediaElement_media_keys() -> js.Value { js.NULL }
pub fn HTMLMediaElement_set_media_keys(mut rt: js.Runtime, media_keys: js.Value) -> js.Value fails { js.Throw } {
    if media_keys.is_nullish() { return js.UNDEFINED }
    fail rt.type_error("parameter 1 is not of type 'MediaKeys'.")
}''','''pub fn HTMLMediaElement_media_keys(mut rt: js.Runtime,this: base.NodeId) -> js.Value { eme_media_keys(mut rt,this) }
pub fn HTMLMediaElement_set_media_keys(mut rt: js.Runtime,this: base.NodeId,media_keys: js.Value) -> js.Value fails { js.Throw } {
    eme_set_media_keys(mut rt,this,media_keys)?
}''')
replace(app/'cdp_commands.blood','            "Blood.getJitStats" => {',r'''            "Blood.emeEnable" => {
                if c.home != 0 { fail cdp_params("EME requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                if !epoch.is_finite() || epoch < 1.0 || epoch > 9007199254740991.0 || epoch.floor() != epoch { fail cdp_params("Invalid epoch") }
                let system = j_str(v,"system")
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No EME heap") }
                let ok = web.native_eme_enable(mut p.runtimes[heap.ix],epoch.to_u64(),system)
                p.close_heap(heap)
                if !ok { fail cdp_params("EME requires an opted-in blank document") }
                .Some("{}")
            }
            "Blood.emeTake" => {
                if c.home != 0 { fail cdp_params("EME requires top frame") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No EME heap") }
                let result = web.native_eme_take(mut p.runtimes[heap.ix])
                p.close_heap(heap)
                if result is .Some(r) {
                    let data = r.data.clone()
                    .Some("{\"epoch\":${r.epoch},\"serial\":${r.serial},\"op\":${q(r.op)},\"data\":${q(data)}}")
                } else { .Some("{}") }
            }
            "Blood.emeAck" => {
                if c.home != 0 { fail cdp_params("EME requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                let serial = j_num(v,"serial",-1.0)
                if !epoch.is_finite() || !serial.is_finite() || epoch < 1.0 || serial < 1.0 || epoch > 9007199254740991.0 || serial > 9007199254740991.0 || epoch.floor() != epoch || serial.floor() != serial { fail cdp_params("Invalid EME request") }
                let session = j_str(v,"session")
                let data = j_str(v,"data")
                let key = j_str(v,"key")
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No EME heap") }
                let ok = web.native_eme_ack(mut p.runtimes[heap.ix],epoch.to_u64(),serial.to_u64(),j_bool(v,"ok",false),session,data,key)
                p.close_heap(heap)
                if !ok { fail cdp_params("Stale or invalid EME acknowledgment") }
                .Some("{}")
            }
            "Blood.emeEncrypted" => {
                if c.home != 0 { fail cdp_params("EME requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                if !epoch.is_finite() || epoch < 1.0 || epoch > 9007199254740991.0 || epoch.floor() != epoch { fail cdp_params("Invalid epoch") }
                let data = j_str(v,"data")
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No EME heap") }
                let ok = web.native_eme_encrypted(mut p.runtimes[heap.ix],epoch.to_u64(),data)
                p.close_heap(heap)
                if !ok { fail cdp_params("Invalid EME init data") }
                .Some("{}")
            }
            "Blood.getJitStats" => {''')
subprocess.run([sys.executable,str(root/'tools/idl/gen.py')],check=True)
print('Applied native temporary EME')
