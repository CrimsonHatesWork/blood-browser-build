#include "fixture-player.hh"
#include <cassert>
#include <iostream>
using namespace std::chrono_literals;
static FixturePlayer::Snapshot wait_state(FixturePlayer& p,FixturePlayer::State state){
  auto deadline=std::chrono::steady_clock::now()+3s;
  while(std::chrono::steady_clock::now()<deadline){auto s=p.snapshot();if(s.state==state)return s;std::this_thread::sleep_for(5ms);}
  std::abort();
}
int main(){
  FixturePlayer p;assert(p.open());std::array<uint8_t,4800*2> silence{};
  assert(p.play());assert(p.snapshot().state==FixturePlayer::State::waiting);
  assert(p.append(silence.data(),silence.size()));
  auto first=wait_state(p,FixturePlayer::State::waiting);assert(first.position==4800&&first.submitted==4800);
  assert(p.pause());assert(p.append(silence.data(),silence.size()));
  assert(p.snapshot().position==4800);std::this_thread::sleep_for(40ms);assert(p.snapshot().position==4800);
  assert(!p.seek(9601));assert(p.seek(2400));assert(p.snapshot().position==2400);
  assert(p.play());std::this_thread::sleep_for(40ms);assert(p.pause());auto paused=p.snapshot();assert(paused.position>2400&&paused.position<9600);
  std::this_thread::sleep_for(50ms);assert(p.snapshot().position==paused.position);
  uint8_t bad[2]={1,0};assert(!p.append(bad,2));
  assert(!p.end(9999));assert(p.end(9600));assert(!p.append(silence.data(),2));
  assert(p.play());auto final=wait_state(p,FixturePlayer::State::ended);assert(final.position==9600);
  assert(final.submitted==4800+7200);
  assert(p.seek(0));assert(p.snapshot().state==FixturePlayer::State::paused);
  std::cout<<"PASS paced ALSA null: underrun/rebuffer, pause, backward seek, range rejection, end, "<<final.submitted<<" actual submitted frames\n";
}
