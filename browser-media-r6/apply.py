"""Apply the opt-in native PCM bridge to the pinned upstream source tree."""
import pathlib, sys
root=pathlib.Path(sys.argv[1])
here=pathlib.Path(__file__).resolve().parent
web=root/'pkg/engine/web'
app=root/'pkg/app'
def edit(path, replacements):
    s=path.read_text()
    for old,new in replacements:
        if s.count(old)!=1: raise RuntimeError(f"{path}: expected exactly one match for {old[:70]!r}, got {s.count(old)}")
        s=s.replace(old,new,1)
    path.write_text(s)
edit(web/'html_state.blood',[('pub struct HtmlState {','pub struct HtmlState {\n    pub native_media_enabled: bool = false\n    pub native_media_opens: u64 = 0\n    pub native_media_ix: u32 = NO_SLOT\n    pub native_media_generation: u64 = 0\n    pub native_media_serial: u64 = 0\n    pub native_media_op: str = ""\n    pub native_media_outgoing: bool = false\n    pub native_media_bytes: Vec<u8> = []\n    pub native_media_target: f64 = 0.0\n    pub native_media_state: u32 = 0\n    pub native_media_wait: Option<js.Root> = .None')])
edit(web/'html_media.blood',[
    ('if rt.host.html_api.media[i].duration.is_finite() { 1 } else { 0 }','if native_media_active(rt.host, i) && rt.host.html_api.native_media_state > 0 && rt.host.html_api.native_media_state < 5 { 4 } else if rt.host.html_api.media[i].duration.is_finite() { 1 } else { 0 }'),
    ('pub fn HTMLMediaElement_seeking() -> bool { false }','pub fn HTMLMediaElement_seeking(mut rt: js.Runtime, this: base.NodeId) -> bool {\n    let i = media_ix(mut rt.host, this)\n    native_media_active(rt.host, i) && rt.host.html_api.native_media_op == "seek"\n}'),
    ('pub fn HTMLMediaElement_ended() -> bool { false }','pub fn HTMLMediaElement_ended(mut rt: js.Runtime, this: base.NodeId) -> bool {\n    let i = media_ix(mut rt.host, this)\n    native_media_active(rt.host, i) && rt.host.html_api.native_media_state == 4\n}'),
    ('pub fn HTMLMediaElement_paused() -> bool { true }','pub fn HTMLMediaElement_paused(mut rt: js.Runtime, this: base.NodeId) -> bool {\n    let i = media_ix(mut rt.host, this)\n    !native_media_active(rt.host, i) || rt.host.html_api.native_media_state != 2\n}'),
    ('pub fn HTMLMediaElement_pause() {}','pub fn HTMLMediaElement_pause(mut rt: js.Runtime, this: base.NodeId) {\n    let i = media_ix(mut rt.host, this)\n    native_media_pause(mut rt, i)\n}'),
    ('pub fn HTMLMediaElement_play(mut rt: js.Runtime) -> js.Value fails { js.Throw } { fail html_error(mut rt, "NotSupportedError") }','pub fn HTMLMediaElement_play(mut rt: js.Runtime, this: base.NodeId) -> js.Value fails { js.Throw } {\n    let i = media_ix(mut rt.host, this)\n    native_media_play(mut rt, i)?\n}'),
    ('    HTMLMediaElement_set_current_time(mut rt, this, 0.0)\n    media_request(mut rt.host, this)','    let i = media_ix(mut rt.host, this)\n    native_media_reset(mut rt, i)\n    rt.host.html_api.media[i].time = 0.0\n    media_request(mut rt.host, this)'),
    ('    rt.host.html_api.media[i].time = value','    if !native_media_seek(mut rt, i, value) { rt.host.html_api.media[i].time = value }'),
    ('        h.html_api.media[i].candidates.clear()','        h.html_api.media[i].candidates.clear()\n        native_media_capture(mut h, i, generation, data.view_of())'),
])
p=web/'gen_html.blood'
s=p.read_text()
for fn in ['seeking','paused','ended','pause']:
    old=f'let _ = web.bind.this_ref(mut rt, a, web.CLS_HTML_MEDIA_ELEMENT, web.CLS_HTML_MEDIA_ELEMENT_END)?'
    target=f'web.HTMLMediaElement_{fn}()'
    i=s.index(target);j=s.rfind(old,0,i)
    if j<0 or i-j>240:raise RuntimeError(fn)
    s=s[:j]+s[j:i].replace(old,'let this = web.bind.this_node(mut rt, a, web.CLS_HTML_MEDIA_ELEMENT, web.CLS_HTML_MEDIA_ELEMENT_END)?',1)+s[i:].replace(target,f'web.HTMLMediaElement_{fn}(mut rt, this)',1)
s=s.replace('let _ = web.bind.this_ref(mut rt, a, web.CLS_HTML_MEDIA_ELEMENT, web.CLS_HTML_MEDIA_ELEMENT_END)?\n    rt.ret = web.HTMLMediaElement_play(mut rt)?','let this = web.bind.this_node(mut rt, a, web.CLS_HTML_MEDIA_ELEMENT, web.CLS_HTML_MEDIA_ELEMENT_END)?\n    rt.ret = web.HTMLMediaElement_play(mut rt, this)?',1)
p.write_text(s)
with (web/'html_media.blood').open('a') as out:
    out.write('\n'+(here/'native_media.blood').read_text().split('namespace web\n',1)[1])
edit(app/'cdp_commands.blood',[
    ('            "Blood.getJitStats" => {','''            "Blood.mediaEnable" => {
                if c.home != 0 || !web.native_media_enable(mut p.host) { fail cdp_params("Native media requires a trusted blank page") }
                .Some("{}")
            }
            "Blood.mediaTake" => {
                if c.home != 0 { fail cdp_params("Native media requires top frame") }
                if web.native_media_take(mut p.host) is .Some(r) {
                    let data = std.enc.base64_str(r.bytes.view_of(), .Standard)
                    .Some("{\\"generation\\":${r.generation},\\"serial\\":${r.serial},\\"op\\":${q(r.op)},\\"target\\":${num(r.target)},\\"data\\":${q(data)}}")
                } else { .Some("{}") }
            }
            "Blood.mediaAck" => {
                if c.home != 0 { fail cdp_params("Native media requires top frame") }
                let g = j_num(v, "generation", -1.0)
                let s = j_num(v, "serial", -1.0)
                let state = j_num(v, "state", -1.0)
                if !g.is_finite() || !s.is_finite() || !state.is_finite() || g < 1.0 || s < 1.0 || g > 9007199254740991.0 || s > 9007199254740991.0 ||
                    g.floor() != g || s.floor() != s || state < 0.0 || state > 5.0 || state.floor() != state { fail cdp_params("Invalid media acknowledgment") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No media heap") }
                let ok = web.native_media_ack(mut p.runtimes[heap.ix], g.to_u64(), s.to_u64(),
                    j_bool(v, "ok", false), state.to_u32(), j_num(v, "time", -1.0))
                p.close_heap(heap)
                if !ok { fail cdp_params("Stale or invalid media acknowledgment") }
                .Some("{}")
            }
            "Blood.getJitStats" => {''')
])
print('Applied R6 experimental native media bridge')
