// Trusted application page only. No HTMLMediaElement shim or remote origins.
(() => {
  let next = 0, pending = new Map(), state = null;
  window.__mediaReply = function(reply) {
    let item = pending.get(reply.id);
    if (!item) return;
    pending.delete(reply.id);
    if (!reply.ok) { item.reject(new Error(reply.error)); return; }
    if (!reply.state || reply.state.generation < (state ? state.generation : 0)) {
      item.reject(new Error("stale media reply")); return;
    }
    state = reply.state;
    item.resolve(state);
  };
  function call(payload) {
    return new Promise((resolve, reject) => {
      let id = ++next;
      pending.set(id, {resolve, reject});
      try { window.__nativeAudio(JSON.stringify({id, request:payload})); }
      catch(e) { pending.delete(id); reject(e); }
    });
  }
  function command(op, extra = {}) {
    if (!state) return Promise.reject(new Error("no media loaded"));
    return call({op, generation:state.generation, ...extra});
  }
  window.mediaBridge = {
    load: source => call({op:"load", source}),
    play: () => command("play"),
    pause: () => command("pause"),
    status: () => command("status"),
    seek: frame => command("seek", {frame}),
    snapshot: () => state
  };
})();
