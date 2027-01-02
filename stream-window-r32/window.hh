// Bounded clear/synthetic PCM streaming window, independent of any DRM/CDM.
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <span>
class StreamWindow {
 public:
  static constexpr uint64_t rate=48000,capacity=rate*3,history=rate;
  enum class Phase { paused,playing,waiting,ended };
  struct Status {uint64_t base,position,end,submitted;Phase phase;bool eof;};
 private:
  std::array<int16_t,capacity> ring_{};
  uint64_t base_=0,pos_=0,end_=0,submitted_=0;
  bool eof_=false;Phase phase_=Phase::paused;
  void reclaim(){base_=std::max(base_,pos_>history?pos_-history:0);}
  void settle(){
    if(phase_==Phase::playing||phase_==Phase::waiting)
      phase_=pos_<end_?Phase::playing:eof_?Phase::ended:Phase::waiting;
  }
 public:
  Status status()const{return{base_,pos_,end_,submitted_,phase_,eof_};}
  uint64_t writable()const{return capacity-(end_-base_);}
  bool append(uint64_t offset,std::span<const int16_t> input){
    if(eof_||offset!=end_||input.empty()||input.size()>writable()||
       input.size()>UINT64_MAX-end_)return false;
    for(auto v:input){ring_[end_%capacity]=v;++end_;}
    settle();return true;
  }
  bool play(){if(phase_==Phase::ended)return false;phase_=Phase::playing;settle();return true;}
  void pause(){if(phase_!=Phase::ended)phase_=Phase::paused;}
  bool seek(uint64_t frame){
    if(frame<base_||frame>end_)return false;
    pos_=frame;
    if(phase_==Phase::ended&&pos_<end_)phase_=Phase::paused;
    if(eof_&&pos_==end_)phase_=Phase::ended;
    settle();return true;
  }
  bool finish(uint64_t frame){if(eof_||frame!=end_)return false;eof_=true;settle();return true;}
  // Called by a real sink after it is ready, not by a GUI clock. The test
  // uses synthetic source samples; the production sink is not wired here.
  size_t consume(std::span<int16_t> output){
    if(phase_!=Phase::playing)return 0;
    auto n=std::min<uint64_t>(output.size(),end_-pos_);
    for(uint64_t i=0;i<n;++i)output[i]=ring_[(pos_+i)%capacity];
    pos_+=n;submitted_+=n;reclaim();settle();return n;
  }
};
