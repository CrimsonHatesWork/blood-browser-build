#include "event_queue.hh"
#include <cassert>
#include <string>
int main() {
  CdmEventQueue q;
  assert(!q.push(1,0,nullptr,1,nullptr,0));
  assert(!q.push(1,0,nullptr,0,nullptr,1));
  const std::string a(CdmEventQueue::max_peer,'A');
  const std::string b(CdmEventQueue::max_payload,'B');
  assert(!q.push(1,0,a.data(),a.size()+1,nullptr,0));
  assert(!q.push(1,0,nullptr,0,b.data(),b.size()+1));
  for (unsigned i=0;i<4;++i) assert(q.push(2,i,nullptr,0,b.data(),b.size()));
  assert(!q.push(2,4,"a",1,nullptr,0));
  auto events=q.take();
  assert(events.size()==4 && events.front().payload.size()==b.size());
  assert(events.back().promise==3);
  for (unsigned i=0;i<CdmEventQueue::max_events;++i) assert(q.push(3,i,nullptr,0,nullptr,0));
  assert(!q.push(3,32,nullptr,0,nullptr,0));
  assert(q.take().size()==CdmEventQueue::max_events);
  assert(q.take().empty());
  assert(q.push(5,0,a.data(),a.size(),nullptr,0));
  assert(q.take().front().peer.size()==a.size());
}
