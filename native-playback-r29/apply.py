"""Apply native playback-control fixture on top of R28 EME and MSE."""
from pathlib import Path
import subprocess,sys
root=Path(sys.argv[1]).resolve();here=Path(__file__).resolve().parent
subprocess.run([sys.executable,str(here.parent/'native-stream-r28/apply.py'),str(root)],check=True)
web=root/'pkg/engine/web';app=root/'pkg/app';idl=root/'tools/idl'
def replace(p,a,b):
    s=p.read_text()
    if s.count(a)!=1:raise RuntimeError((p,a,s.count(a)))
    p.write_text(s.replace(a,b,1))
(web/'r29_playback.blood').write_text((here/'playback.blood').read_text())
replace(web/'native_eme.blood','rt.new_object_with(js.NULL,js.CLASS_OBJECT,33)','rt.new_object_with(js.NULL,js.CLASS_OBJECT,42)')
replace(web/'native_eme.blood','for i in 0u32..33u32','for i in 0u32..42u32')
replace(web/'native_eme.blood','    let opens = rt.host.view.scripts.opens.to_u64()','    for i in [33u32,34u32,35u32,36u32,37u32,38u32,40u32,41u32] { eme_set(mut rt,o,i,0) }\n    let opens = rt.host.view.scripts.opens.to_u64()')
replace(web/'r28_mse.blood','    eme_set(mut rt,o,31,frames)','    eme_set(mut rt,o,31,frames)\n    r29_stream_update(mut rt,o,op,old_frames,frames)')
p=web/'html_media.blood'
replace(p,'pub struct TimeRanges {}','pub struct TimeRanges { pub end: f64 = 0.0 }')
replace(p,'pub fn HTMLMediaElement_ready_state(mut rt: js.Runtime, this: base.NodeId) -> u16 {','pub fn HTMLMediaElement_ready_state(mut rt: js.Runtime, this: base.NodeId) -> u16 {\n    if r29_for(mut rt,this).is_object() { return r29_ready(mut rt,this) }')
replace(p,'pub fn HTMLMediaElement_seeking() -> bool { false }','pub fn HTMLMediaElement_seeking(mut rt: js.Runtime,this: base.NodeId) -> bool { r29_seeking(mut rt,this) }')
replace(p,'pub fn HTMLMediaElement_ended() -> bool { false }','pub fn HTMLMediaElement_ended(mut rt: js.Runtime,this: base.NodeId) -> bool { r29_ended(mut rt,this) }')
replace(p,'pub fn HTMLMediaElement_paused() -> bool { true }','pub fn HTMLMediaElement_paused(mut rt: js.Runtime,this: base.NodeId) -> bool { r29_paused(mut rt,this) }')
replace(p,'pub fn HTMLMediaElement_pause() {}','pub fn HTMLMediaElement_pause(mut rt: js.Runtime,this: base.NodeId) { r29_pause(mut rt,this) }')
replace(p,'pub fn HTMLMediaElement_play(mut rt: js.Runtime) -> js.Value fails { js.Throw } { fail html_error(mut rt, "NotSupportedError") }','pub fn HTMLMediaElement_play(mut rt: js.Runtime,this: base.NodeId) -> js.Value fails { js.Throw } { r29_play(mut rt,this)? }')
replace(p,'pub fn HTMLMediaElement_set_current_time(mut rt: js.Runtime, this: base.NodeId, value: f64) {','pub fn HTMLMediaElement_set_current_time(mut rt: js.Runtime, this: base.NodeId, value: f64) {\n    if r29_seek(mut rt,this,value) { return }')
replace(p,'pub fn HTMLMediaElement_buffered(mut rt: js.Runtime) -> Handle { add_time_ranges(mut rt, TimeRanges {}) }','''pub fn HTMLMediaElement_buffered(mut rt: js.Runtime,this: base.NodeId) -> Handle {
    let o = r29_for(mut rt,this)
    let end = if o.is_object() { eme_n(rt,o,31).to_f64()/48000.0 } else { 0.0 }
    add_time_ranges(mut rt,TimeRanges { end })
}''')
replace(p,'pub fn HTMLMediaElement_seekable(mut rt: js.Runtime) -> Handle { add_time_ranges(mut rt, TimeRanges {}) }','pub fn HTMLMediaElement_seekable(mut rt: js.Runtime,this: base.NodeId) -> Handle { HTMLMediaElement_buffered(mut rt,this) }')
replace(p,'pub fn TimeRanges_length() -> u32 { 0 }','pub fn TimeRanges_length(rt: js.Runtime,this: Handle) -> u32 { if rt.host.slots.time_ranges.at[this.ix].end > 0.0 { 1 } else { 0 } }')
replace(p,'pub fn TimeRanges_start(mut rt: js.Runtime, i: u32) -> f64 fails { js.Throw } { let _ = i; fail html_error(mut rt, "IndexSizeError") }','pub fn TimeRanges_start(mut rt: js.Runtime,this: Handle,i: u32) -> f64 fails { js.Throw } { if i == 0 && TimeRanges_length(rt,this) == 1 { return 0.0 };fail html_error(mut rt,"IndexSizeError") }')
replace(p,'pub fn TimeRanges_end(mut rt: js.Runtime, i: u32) -> f64 fails { js.Throw } { let _ = i; fail html_error(mut rt, "IndexSizeError") }','pub fn TimeRanges_end(mut rt: js.Runtime,this: Handle,i: u32) -> f64 fails { js.Throw } { if i == 0 && TimeRanges_length(rt,this) == 1 { return rt.host.slots.time_ranges.at[this.ix].end };fail html_error(mut rt,"IndexSizeError") }')
replace(app/'cdp_commands.blood','            "Blood.getJitStats" => {',r'''            "Blood.playbackEnable" => {
                if c.home != 0 { fail cdp_params("Playback requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                if !epoch.is_finite() || epoch < 1.0 || epoch > 9007199254740991.0 || epoch.floor() != epoch { fail cdp_params("Invalid epoch") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No playback heap") }
                let ok = web.native_playback_enable(mut p.runtimes[heap.ix],epoch.to_u64())
                p.close_heap(heap)
                if !ok { fail cdp_params("Invalid playback enable") }
                .Some("{}")
            }
            "Blood.playbackTake" => {
                if c.home != 0 { fail cdp_params("Playback requires top frame") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No playback heap") }
                let result = web.native_playback_take(mut p.runtimes[heap.ix])
                p.close_heap(heap)
                if result is .Some(r) {
                    .Some("{\"epoch\":${r.epoch},\"serial\":${r.serial},\"op\":${q(r.op)},\"target\":${r.target}}")
                } else { .Some("{}") }
            }
            "Blood.playbackAck" => {
                if c.home != 0 { fail cdp_params("Playback requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                let serial = j_num(v,"serial",-1.0)
                let state = j_num(v,"state",-1.0)
                let pos = j_num(v,"position",-1.0)
                if !epoch.is_finite() || !serial.is_finite() || !state.is_finite() || !pos.is_finite() || epoch < 1.0 || serial < 1.0 || epoch > 9007199254740991.0 || serial > 9007199254740991.0 || epoch.floor() != epoch || serial.floor() != serial || state < 1.0 || state > 5.0 || state.floor() != state || pos < 0.0 || pos > 60000.0 || pos.floor() != pos { fail cdp_params("Invalid playback acknowledgment") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No playback heap") }
                let ok = web.native_playback_ack(mut p.runtimes[heap.ix],epoch.to_u64(),serial.to_u64(),j_bool(v,"ok",false),state.to_u64(),pos.to_u64())
                p.close_heap(heap)
                if !ok { fail cdp_params("Stale or invalid playback acknowledgment") }
                .Some("{}")
            }
            "Blood.playbackReport" => {
                if c.home != 0 { fail cdp_params("Playback requires top frame") }
                let epoch = j_num(v,"epoch",-1.0)
                let serial = j_num(v,"serial",-1.0)
                let seq = j_num(v,"seq",-1.0)
                let state = j_num(v,"state",-1.0)
                let pos = j_num(v,"position",-1.0)
                if !epoch.is_finite() || !serial.is_finite() || !seq.is_finite() || !state.is_finite() || !pos.is_finite() || epoch < 1.0 || serial < 0.0 || seq < 1.0 || epoch > 9007199254740991.0 || serial > 9007199254740991.0 || seq > 9007199254740991.0 || epoch.floor() != epoch || serial.floor() != serial || seq.floor() != seq || state < 1.0 || state > 5.0 || state.floor() != state || pos < 0.0 || pos > 60000.0 || pos.floor() != pos { fail cdp_params("Invalid playback report") }
                let .Some(heap) = p.open_heap(c.frames[c.home].doc) else { fail cdp_params("No playback heap") }
                let ok = web.native_playback_report(mut p.runtimes[heap.ix],epoch.to_u64(),serial.to_u64(),seq.to_u64(),state.to_u64(),pos.to_u64())
                p.close_heap(heap)
                if !ok { fail cdp_params("Stale or invalid playback report") }
                .Some("{}")
            }
            "Blood.getJitStats" => {''')
subprocess.run([sys.executable,str(idl/'gen.py')],check=True)
print("Applied R29 native playback control atop R28")
