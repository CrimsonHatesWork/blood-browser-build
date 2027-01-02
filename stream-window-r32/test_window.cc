#include "window.hh"
#include <cassert>
#include <iostream>
int main(){
  StreamWindow w;
  std::array<int16_t,4800> src{},out{};
  constexpr auto total=StreamWindow::rate*180;
  auto sample=[](uint64_t x){return static_cast<int16_t>((x%1021)-510);};
  assert(w.play()&&w.status().phase==StreamWindow::Phase::waiting);
  uint64_t write=0,read=0;
  auto push=[&]{
    for(size_t i=0;i<src.size();i++)src[i]=sample(write+i);
    assert(w.append(write,src));write+=src.size();
  };
  while(w.writable()>=src.size())push();
  assert(!w.append(write,src)&&!w.append(0,src));
  w.pause();assert(w.consume(out)==0&&w.status().position==0);assert(w.play());
  while(read<total){
    if(write<total&&w.writable()>=src.size())push();
    auto n=w.consume(out);assert(n>0);
    for(size_t i=0;i<n;i++)assert(out[i]==sample(read+i));
    read+=n;
    assert(w.status().end-w.status().base<=StreamWindow::capacity);
    if(read==StreamWindow::rate*2){
      auto at=w.status().position;assert(w.seek(at-4800));
      assert(w.consume(out)==4800&&w.status().position==at);
      for(size_t i=0;i<out.size();i++)assert(out[i]==sample(at-4800+i));
    }
  }
  assert(write==total&&w.finish(total)&&w.status().phase==StreamWindow::Phase::ended);
  assert(!w.seek(0)&&w.seek(total-4800)&&w.status().phase==StreamWindow::Phase::paused);
  assert(w.play());assert(w.consume(out)==4800&&w.status().phase==StreamWindow::Phase::ended);
  assert(!w.append(total,src));
  std::cout<<"PASS 180 seconds synthetic PCM; fixed "<<sizeof(StreamWindow)
           <<" bytes window; exact wraparound, backpressure, pause, retained seek, EOF/replay\n";
}
