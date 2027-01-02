"""R37: normal loopback document clear-only MSE, separate from private EME.
The launch host must register exact current document after verifying its decoder.
The CDM variant requires an explicitly registered local host and never exposes DRM on arbitrary sites.
"""
from pathlib import Path
import subprocess,sys
root=Path(sys.argv[1]).resolve();here=Path(__file__).resolve().parent
if '--already-r34' not in sys.argv:
    subprocess.run([sys.executable,str(here.parent/'slipmat-launch-r33/apply.py'),str(root)],check=True)
web=root/'pkg/engine/web';app=root/'pkg/app'
def replace(p,a,b):
    s=p.read_text()
    if s.count(a)!=1:raise RuntimeError((p,a,s.count(a)))
    p.write_text(s.replace(a,b,1))
replace(web/'html_state.blood','    pub native_eme_probe: u64 = 0','    pub native_eme_probe: u64 = 0\n    pub native_eme_url: str = ""')
p=web/'native_eme.blood'
replace(p,'if packed == 0 || rt.host.doc.url != "about:blank" { return js.UNDEFINED }','if packed == 0 { return js.UNDEFINED }')
replace(p,'    o\n}\npriv fn eme_n','''    if !rt.host.html_api.native_eme_url.is_empty() {
        if rt.host.doc.url != rt.host.html_api.native_eme_url { return js.UNDEFINED }
    } else if rt.host.doc.url != "about:blank" { return js.UNDEFINED }
    o
}
priv fn eme_n''')
replace(p,'pub fn native_eme_enable(mut rt: js.Runtime, epoch: u64, system: str) -> bool {','''pub fn native_eme_enable(mut rt: js.Runtime, epoch: u64, system: str) -> bool {
    if system != "org.slipmat.fixture" && system != "com.widevine.alpha" { return false }
    if rt.host.doc.url != "about:blank" { return false }
    r37_enable(mut rt,epoch,system,"")
}
/// Clear-only document-bound host registration. Exact URL, not a wildcard.
/// Caller is the private CDP host on the top-level loopback page.
pub fn native_clear_stream_enable(mut rt: js.Runtime,epoch: u64,url: str) -> bool {
    if !fetch_origin(url).starts_with("http://127.0.0.1:") || url != rt.host.doc.url { return false }
    if !r37_enable(mut rt,epoch,"org.slipmat.clear",url) { return false }
    let o = eme_root(rt)
    if !o.is_object() { return false }
    eme_set(mut rt,o,18,1)
    true
}
/// The launch host must already own a real authorized vendor instance
/// for Widevine, or use the separately named non-decrypting fixture.
pub fn native_local_eme_enable(mut rt: js.Runtime,epoch: u64,url: str,system: str) -> bool {
    if system != "org.slipmat.fixture" && system != "com.widevine.alpha" { return false }
    if !fetch_origin(url).starts_with("http://127.0.0.1:") || url != rt.host.doc.url { return false }
    r37_enable(mut rt,epoch,system,url)
}
priv fn r37_enable(mut rt: js.Runtime, epoch: u64, system: str, url: str) -> bool {''')
replace(p,'if rt.host.doc.url != "about:blank" || rt.host.html_api.native_eme_probe != 0','if rt.host.html_api.native_eme_probe != 0')
replace(p,'    if system != "org.slipmat.fixture" && system != "com.widevine.alpha" { return false }\n    let o','    let o')
replace(p,'rt.new_object_with(js.NULL,js.CLASS_OBJECT,42)','rt.new_object_with(js.NULL,js.CLASS_OBJECT,44)')
replace(p,'for i in 0u32..42u32','for i in 0u32..44u32')
replace(p,'    rt.set_hidden(o,2,v)\n    true','''    rt.set_hidden(o,2,v)
    if system == "org.slipmat.clear" { eme_set(mut rt,o,43,1) }
    else { eme_set(mut rt,o,43,0) }
    rt.host.html_api.native_eme_url = base.own(url)
    if !url.is_empty() {
        let bound = rt.str(base.own(url))
        rt.set_hidden(o,42,bound)
    }
    true''')
replace(p,'    if !o.is_object() || system != rt.to_utf8(rt.hidden(o,2))','    if !o.is_object() || eme_n(rt,o,43) == 1 || system != rt.to_utf8(rt.hidden(o,2))')
replace(p,'    let attached = eme_n(rt,o,16)\n    if keys.is_nullish() {',
    '    let attached = eme_n(rt,o,16)\n    if eme_n(rt,o,43) == 1 { if keys.is_nullish() { return js.UNDEFINED };fail rt.type_error("Clear provider cannot attach MediaKeys") }\n    if keys.is_nullish() {')
replace(p,'if !o.is_object() || eme_n(rt,o,1) != epoch || data.len() > 87384','if !o.is_object() || eme_n(rt,o,43) == 1 || eme_n(rt,o,1) != epoch || data.len() > 87384')
p=web/'r28_mse.blood' 
replace(p,'    let url = "blob:null/${fetch_nonce(mut rt.host)}"','''    let origin = if rt.hidden(o,42).is_string() { WindowOrWorkerGlobalScope_origin(rt) } else { "null" }
    let url = "blob:$origin/${fetch_nonce(mut rt.host)}"''')
replace(p,'    if eme_n(rt,o,16) != i.to_u64() { return false }','''    if eme_n(rt,o,43) == 1 && eme_n(rt,o,16) == NO_SLOT.to_u64() {
        eme_set(mut rt,o,16,i.to_u64())
    }
    if eme_n(rt,o,16) != i.to_u64() { return false }''')
replace(p,'if ok && frames > 0 && (rt.to_utf8(rt.hidden(o,2)) != "com.widevine.alpha"','if ok && frames > 0 && eme_n(rt,o,43) != 1 && (rt.to_utf8(rt.hidden(o,2)) != "com.widevine.alpha"')
p=web/'r29_playback.blood'
replace(p,'if rt.to_utf8(rt.hidden(o,2)) != "com.widevine.alpha" || eme_n(rt,o,6) != 2 || !rt.hidden(o,15).is_string() { return false }','if eme_n(rt,o,43) != 1 && (rt.to_utf8(rt.hidden(o,2)) != "com.widevine.alpha" || eme_n(rt,o,6) != 2 || !rt.hidden(o,15).is_string()) { return false }')
replace(app/'cdp_commands.blood','            "Blood.getJitStats" => {',r'''            "Blood.clearStreamEnable" => {
                if c.home != 0 { fail cdp_params("Clear stream requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                if !epoch.is_finite() || epoch < 1.0 || epoch > 9007199254740991.0 || epoch.floor() != epoch { fail cdp_params("Invalid epoch") }
                let url = j_str(v,"url")
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No clear stream heap") }
                let ok = web.native_clear_stream_enable(mut p.runtimes[heap.ix],epoch.to_u64(),url)
                p.close_heap(heap)
                if !ok { fail cdp_params("Invalid clear stream enable") }
                .Some("{}")
            }
            "Blood.localEmeEnable" => {
                if c.home != 0 { fail cdp_params("EME requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                if !epoch.is_finite() || epoch < 1.0 || epoch > 9007199254740991.0 || epoch.floor() != epoch { fail cdp_params("Invalid epoch") }
                let url = j_str(v,"url")
                let system = j_str(v,"system")
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No EME heap") }
                let ok = web.native_local_eme_enable(mut p.runtimes[heap.ix],epoch.to_u64(),url,system)
                p.close_heap(heap)
                if !ok { fail cdp_params("Invalid local EME enable") }
                .Some("{}")
            }
            "Blood.getJitStats" => {''')
subprocess.run([sys.executable,str(root/'tools/idl/gen.py')],check=True)
print("Applied R37 document-bound local MSE and EME. No default web DRM support.")
