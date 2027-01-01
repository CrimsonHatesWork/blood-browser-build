// SPDX-License-Identifier: GPL-3.0-or-later
// Bounded opaque callback transport. The caller owns serialization between
// push/take; no CDM calls, network, payload logging or key handling here.
#pragma once
#include <cstdint>
#include <deque>
#include <cstddef>
#include <vector>
#include <new>
#include <utility>

struct CdmEvent {
  uint32_t code=0, promise=0;
  std::vector<uint8_t> peer, payload;
};
class CdmEventQueue {
 public:
  static constexpr size_t max_events=32, max_peer=256, max_payload=64*1024, max_total=256*1024;
  bool push(uint32_t code,uint32_t promise,const char* peer,uint32_t peer_size,
            const char* payload,uint32_t payload_size) {
    if ((peer_size && !peer) || (payload_size && !payload) ||
        peer_size>max_peer || payload_size>max_payload ||
        events_.size()>=max_events || size_t(peer_size)+payload_size>max_total-bytes_) return false;
    try {
      CdmEvent event;
      event.code=code;event.promise=promise;
      if (peer_size) event.peer.assign(peer,peer+peer_size);
      if (payload_size) event.payload.assign(payload,payload+payload_size);
      events_.push_back(std::move(event));
      bytes_+=size_t(peer_size)+payload_size;
      return true;
    } catch (const std::bad_alloc&) { return false; }
  }
  bool empty() const { return events_.empty(); }
  std::deque<CdmEvent> take() {
    std::deque<CdmEvent> out;
    out.swap(events_);
    bytes_=0;
    return out;
  }
 private:
  std::deque<CdmEvent> events_;
  size_t bytes_=0;
};
