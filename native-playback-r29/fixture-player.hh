// Private synthetic-silence playback fixture. One bounded PCM buffer, one
// paced output worker. Never exports PCM. ALSA null is the only test sink.
#pragma once
#include <algorithm>
#include <array>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <dlfcn.h>
#include <mutex>
#include <thread>
#include <vector>
struct PlayerPcm;
class FixturePlayer {
 public:
  enum class State:uint8_t { paused=1,playing=2,waiting=3,ended=4,error=5 };
  struct Snapshot {State state;uint32_t buffered,position;bool eof;uint64_t submitted;};
  static constexpr uint32_t rate=48000, block=480, capacity=60000;
 private:
  void* lib_=nullptr;
  PlayerPcm* pcm_=nullptr;
  long (*write_)(PlayerPcm*,const void*,unsigned long)=nullptr;
  int (*drain_)(PlayerPcm*)=nullptr;
  int (*close_)(PlayerPcm*)=nullptr;
  std::mutex lock_;
  std::condition_variable cv_;
  std::thread worker_;
  // Bounded retained fixture permits seek within decoded range. No full-track
  // allocation beyond this fixed maximum. Production needs window eviction.
  std::array<int16_t,capacity> data_{};
  uint32_t buffered_=0,pos_=0;
  uint64_t submitted_=0;
  bool eof_=false,quit_=false;
  State state_=State::paused;
  void run(){
    std::unique_lock<std::mutex> l(lock_);
    auto deadline=std::chrono::steady_clock::now();
    while(!quit_){
      if(state_!=State::playing||pos_==buffered_){
        if(state_==State::playing&&pos_==buffered_){
          if(eof_){if(drain_(pcm_)<0)state_=State::error;else state_=State::ended;}
          else state_=State::waiting;
          cv_.notify_all();
        }
        cv_.wait(l,[&]{return quit_||(state_==State::playing&&pos_<buffered_);});
        deadline=std::chrono::steady_clock::now();
        if(quit_)break;
      }
      // Null device has no hardware rate. Pace one block by monotonic time;
      // waking early after pause/seek cannot advance the old position.
      uint32_t n=std::min(block,buffered_-pos_);
      deadline=std::max(deadline,std::chrono::steady_clock::now())+
        std::chrono::nanoseconds(uint64_t(n)*1000000000ull/rate);
      auto before=pos_;
      if(cv_.wait_until(l,deadline,[&]{return quit_||state_!=State::playing||pos_!=before;}))continue;
      if(quit_||state_!=State::playing||pos_!=before)continue;
      size_t off=0;
      while(off<n){long w=write_(pcm_,data_.data()+pos_+off,n-off);if(w<=0||static_cast<size_t>(w)>n-off){state_=State::error;break;}off+=w;}
      pos_+=static_cast<uint32_t>(off);submitted_+=off;
      if(state_==State::playing&&pos_==buffered_){
        if(eof_){if(drain_(pcm_)<0)state_=State::error;else state_=State::ended;}
        else state_=State::waiting;
      }
      cv_.notify_all();
    }
  }
 public:
  FixturePlayer()=default;FixturePlayer(const FixturePlayer&)=delete;FixturePlayer&operator=(const FixturePlayer&)=delete;
  ~FixturePlayer(){
    {std::lock_guard<std::mutex> g(lock_);quit_=true;cv_.notify_all();}
    if(worker_.joinable())worker_.join();
    if(pcm_&&close_)close_(pcm_);
    if(lib_)dlclose(lib_);
  }
  bool open(){
    if(worker_.joinable()||lib_)return false;
    lib_=dlopen("libasound.so.2",RTLD_NOW|RTLD_LOCAL);if(!lib_)return false;
    auto open=reinterpret_cast<int(*)(PlayerPcm**,const char*,int,int)>(dlsym(lib_,"snd_pcm_open"));
    auto fmt=reinterpret_cast<int(*)(const char*)>(dlsym(lib_,"snd_pcm_format_value"));
    auto params=reinterpret_cast<int(*)(PlayerPcm*,int,int,unsigned,unsigned,int,unsigned)>(dlsym(lib_,"snd_pcm_set_params"));
    write_=reinterpret_cast<long(*)(PlayerPcm*,const void*,unsigned long)>(dlsym(lib_,"snd_pcm_writei"));
    drain_=reinterpret_cast<int(*)(PlayerPcm*)>(dlsym(lib_,"snd_pcm_drain"));
    close_=reinterpret_cast<int(*)(PlayerPcm*)>(dlsym(lib_,"snd_pcm_close"));
    if(!open||!fmt||!params||!write_||!drain_||!close_||open(&pcm_,"null",0,0)!=0||params(pcm_,fmt("S16_LE"),3,1,rate,1,50000)!=0)return false;
    worker_=std::thread([this]{run();});return true;
  }
  bool append(const uint8_t* b,size_t bytes){
    std::lock_guard<std::mutex> g(lock_);
    if(!worker_.joinable()||eof_||state_==State::error||!b||bytes%2||bytes/2>capacity-buffered_)return false;
    for(size_t i=0;i<bytes;i++)if(b[i]!=0)return false;
    std::memcpy(data_.data()+buffered_,b,bytes);buffered_+=static_cast<uint32_t>(bytes/2);
    if(state_==State::waiting&&pos_<buffered_)state_=State::playing;
    cv_.notify_all();return true;
  }
  bool play(){
    std::lock_guard<std::mutex> g(lock_);
    if(!worker_.joinable()||state_==State::error||(eof_&&pos_==buffered_))return false;
    state_=pos_<buffered_?State::playing:State::waiting;cv_.notify_all();return true;
  }
  bool pause(){
    std::lock_guard<std::mutex> g(lock_);
    if(!worker_.joinable()||state_==State::error)return false;
    if(state_!=State::ended)state_=State::paused;
    cv_.notify_all();return true;
  }
  bool seek(uint32_t at){
    std::lock_guard<std::mutex> g(lock_);
    if(!worker_.joinable()||state_==State::error||at>buffered_)return false;
    bool active=state_==State::playing||state_==State::waiting;
    pos_=at;
    if(eof_&&pos_==buffered_)state_=State::ended;
    else if(active)state_=pos_<buffered_?State::playing:State::waiting;
    else state_=State::paused;
    cv_.notify_all();return true;
  }
  bool end(uint32_t expected){
    std::lock_guard<std::mutex> g(lock_);
    if(!worker_.joinable()||eof_||state_==State::error||expected!=buffered_)return false;
    eof_=true;
    if(pos_==buffered_&&(state_==State::waiting||state_==State::playing))state_=State::ended;
    cv_.notify_all();return true;
  }
  Snapshot snapshot(){std::lock_guard<std::mutex>g(lock_);return{state_,buffered_,pos_,eof_,submitted_};}
};
