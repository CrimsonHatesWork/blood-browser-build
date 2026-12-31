"""Bind a single trusted, blank Blood Browser page to the local media supervisor."""
import asyncio
import json
from pathlib import Path
from bridge import BridgeError

class CDPBridge:
    def __init__(self, page, bridge):
        self.page, self.bridge = page, bridge
        self.context_id = None
        self.session = None
        self.revoked = False
        self.last_id = 0
        self.lock = asyncio.Lock()
        self.tasks = set()

    async def install(self):
        if self.page.url != "about:blank":
            raise BridgeError("bridge requires a new trusted blank page")
        self.session = await self.page.context.new_cdp_session(self.page)
        contexts = []
        self.session.on("Runtime.executionContextCreated", lambda e: contexts.append(e["context"]))
        await self.session.send("Runtime.enable")
        contexts = [c for c in contexts if c.get("auxData", {}).get("isDefault") is True]
        if len(contexts) != 1:
            raise BridgeError(f"ambiguous execution context: {len(contexts)}")
        self.context_id = contexts[0]["id"]
        self.session.on("Runtime.bindingCalled", self._event)
        self.session.on("Runtime.executionContextsCleared", lambda _: self.revoke())
        self.session.on("Runtime.executionContextDestroyed", self._destroyed)
        self.page.on("framenavigated", lambda _: self.revoke())
        self.page.on("close", lambda _: self.revoke())
        await self.session.send("Runtime.addBinding", {
            "name":"__nativeAudio", "executionContextId":self.context_id})
        await self.page.evaluate(Path(__file__).with_name("client.js").read_text())

    def _destroyed(self, event):
        if event.get("executionContextId") == self.context_id:
            self.revoke()

    def revoke(self):
        if self.revoked:
            return
        self.revoked = True
        # Callback runs in event loop; lock protects current native call.
        task = asyncio.create_task(self._cleanup())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _cleanup(self):
        async with self.lock:
            await asyncio.to_thread(self.bridge.close)

    def _event(self, event):
        if (self.revoked or event.get("name") != "__nativeAudio"
            or event.get("executionContextId") != self.context_id):
            return
        if len(self.tasks) >= 16:
            self.revoke()
            return
        task = asyncio.create_task(self._handle(event))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _handle(self, event):
        async with self.lock:
            if self.revoked or self.page.url != "about:blank":
                return
            try:
                payload = event.get("payload", "")
                if not isinstance(payload, str) or len(payload) > 2048:
                    return
                data = json.loads(payload)
                if not isinstance(data, dict) or set(data) != {"id", "request"}:
                    return
                request_id = data["id"]
                if type(request_id) is not int or not self.last_id < request_id <= (1 << 53)-1:
                    return
                self.last_id = request_id
            except (ValueError, TypeError):
                return
            try:
                state = await asyncio.to_thread(self.bridge.request, data["request"])
                reply = {"id":request_id, "ok":True, "state":state}
            except BridgeError as e:
                reply = {"id":request_id, "ok":False, "error":str(e)}
            except OSError:
                reply = {"id":request_id, "ok":False, "error":"native media operation failed"}
            if not self.revoked and self.page.url == "about:blank":
                try:
                    await self.session.send("Runtime.evaluate", {
                        "expression":"window.__mediaReply("+json.dumps(reply, ensure_ascii=True)+")",
                        "contextId":self.context_id})
                except Exception:
                    self.revoke()

    async def close(self):
        self.revoked = True
        await self._cleanup()
        if self.tasks:
            await asyncio.gather(*list(self.tasks), return_exceptions=True)
        if self.session:
            try:
                await self.session.detach()
            except Exception:
                pass
