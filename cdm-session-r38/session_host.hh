// Bounded, in-memory CDM session service. All CDM calls on the owning thread.
// No network, persistent licences, key extraction or output-protection claims.
#pragma once
#include "cdm_module.hh"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <deque>
#include <map>
#include <mutex>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>
#include <cmath>

namespace r38 {
using Clock = std::chrono::steady_clock;
struct Message { cdm::MessageType kind; std::vector<char> bytes; };
struct Session {
  bool closed=false, closing=false, usable=false;
  double expiry=0;
  std::deque<Message> messages;
};
enum class Operation { create, update, close };
struct Pending { Operation op; std::string id; };
class Buffer final : public cdm::Buffer {
  std::vector<uint8_t> bytes; uint32_t used=0;
 public:
  explicit Buffer(uint32_t n):bytes(n){}
  void Destroy() override { delete this; }
  uint32_t Capacity() const override {return bytes.size();}
  uint8_t* Data() override {return bytes.data();}
  void SetSize(uint32_t n) override {used=n<=bytes.size()?n:0;}
  uint32_t Size() const override {return used;}
};
class Host final : public cdm::Host_10 {
 public:
  std::atomic<int> initialized{0};
  std::atomic<bool> failed{false};
  std::mutex mutex;
  std::map<uint32_t,Pending> pending;
  std::map<uint32_t,bool> results;
  std::map<std::string,Session> sessions;
  std::map<uint32_t,std::string> created;
  std::map<std::string,std::deque<Message>> early;
  unsigned query_count=0,query_done=0;
  struct Timer { Clock::time_point deadline; void* context; };
  std::vector<Timer> timers;
  uint32_t next=1;
  static void* get(int v,void* p) {
    return v==cdm::Host_10::kVersion?static_cast<cdm::Host_10*>(static_cast<Host*>(p)):nullptr;
  }
  uint32_t begin(Operation op, std::string id={}) {
    std::lock_guard g(mutex);
    if(failed || pending.size()+results.size()>=64 || next==0) throw std::runtime_error("promise limit");
    if(op==Operation::create) {
      size_t count=sessions.size();
      for(auto& [p,v]:pending) if(v.op==Operation::create) ++count;
      if(count>=8) throw std::runtime_error("session limit");
    } else {
      auto it=sessions.find(id);
      if(it==sessions.end()||it->second.closed||it->second.closing) throw std::runtime_error("invalid session");
      for(auto& [p,v]:pending) if(v.id==id) throw std::runtime_error("session operation pending");
      if(op==Operation::close) it->second.closing=true;
    }
    const uint32_t p=next++;pending.emplace(p,Pending{op,std::move(id)});return p;
  }
  uint32_t create(cdm::ContentDecryptionModule_10& c,const std::vector<uint8_t>& init) {
    if(init.empty()||init.size()>65536) throw std::runtime_error("init bounds");
    auto p=begin(Operation::create);c.CreateSessionAndGenerateRequest(p,cdm::kTemporary,cdm::kCenc,init.data(),init.size());return p;
  }
  uint32_t update(cdm::ContentDecryptionModule_10& c,const std::string& id,const std::vector<uint8_t>& opaque) {
    if(opaque.empty()||opaque.size()>1024*1024) throw std::runtime_error("response bounds");
    auto p=begin(Operation::update,id);c.UpdateSession(p,id.data(),id.size(),opaque.data(),opaque.size());return p;
  }
  uint32_t close(cdm::ContentDecryptionModule_10& c,const std::string& id) {
    auto p=begin(Operation::close,id);c.CloseSession(p,id.data(),id.size());return p;
  }
  cdm::Buffer* Allocate(uint32_t n) override {
    if(!n||n>8*1024*1024){failed=true;return nullptr;}try{return new Buffer(n);}catch(...){failed=true;return nullptr;}
  }
  void SetTimer(int64_t dt,void* c) override {
    std::lock_guard g(mutex);
    if(dt<0||dt>86400000||timers.size()>=64){failed=true;return;}
    timers.push_back({Clock::now()+std::chrono::milliseconds(dt),c});
  }
  cdm::Time GetCurrentWallTime() override {return std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();}
  void OnInitialized(bool ok) override {initialized=ok?1:-1;}
  void OnResolveKeyStatusPromise(uint32_t,cdm::KeyStatus) override {failed=true;}
  void OnResolveNewSessionPromise(uint32_t p,const char* id,uint32_t len) override {
    std::lock_guard g(mutex);
    auto it=pending.find(p);
    if(it==pending.end()||it->second.op!=Operation::create||!id||!len||len>256){failed=true;return;}
    std::string key(id,len);
    if(sessions.count(key)){failed=true;return;}
    auto& session=sessions[key];
    if(auto e=early.find(key);e!=early.end()){session.messages=std::move(e->second);early.erase(e);}
    created[p]=key;results[p]=true;pending.erase(it);
  }
  void OnResolvePromise(uint32_t p) override {
    std::lock_guard g(mutex);
    auto it=pending.find(p);
    if(it==pending.end()||it->second.op==Operation::create){failed=true;return;}
    results[p]=true;pending.erase(it);
  }
  void OnRejectPromise(uint32_t p,cdm::Exception,uint32_t,const char*,uint32_t) override {
    std::lock_guard g(mutex);
    auto it=pending.find(p);if(it==pending.end()){failed=true;return;}
    if(it->second.op==Operation::close) sessions.at(it->second.id).closing=false;
    results[p]=false;pending.erase(it);
  }
  void OnSessionMessage(const char* id,uint32_t len,cdm::MessageType kind,const char* message,uint32_t size) override {
    std::lock_guard g(mutex);
    if(!id||!len||len>256||!message||!size||size>1024*1024||kind>cdm::kIndividualizationRequest){failed=true;return;}
    std::string key(id,len);auto it=sessions.find(key);
    if(it!=sessions.end()&&(it->second.closed||it->second.closing)) return;
    if(it==sessions.end()) {
      bool creating=false;for(auto& [p,v]:pending)if(v.op==Operation::create)creating=true;
      if(!creating||(!early.count(key)&&early.size()>=8)){failed=true;return;}
    }
    auto& q=it==sessions.end()?early[key]:it->second.messages;
    if(q.size()>=4){failed=true;return;}
    q.push_back({kind,{message,message+size}});
  }
  void OnSessionKeysChange(const char* id,uint32_t len,bool,const cdm::KeyInformation* keys,uint32_t count) override {
    std::lock_guard g(mutex);
    if(!id||!len||len>256||count>64||(count&&!keys)){failed=true;return;}
    auto it=sessions.find(std::string(id,len));if(it==sessions.end()){failed=true;return;}
    if(it->second.closed||it->second.closing)return;
    it->second.usable=false;
    for(uint32_t i=0;i<count;++i) if(keys[i].status==cdm::kUsable) it->second.usable=true;
  }
  void OnExpirationChange(const char* id,uint32_t len,cdm::Time expiry) override {
    std::lock_guard g(mutex);
    if(!id||!len||len>256||!std::isfinite(expiry)){failed=true;return;}
    auto it=sessions.find(std::string(id,len));if(it==sessions.end()){failed=true;return;}
    if(!it->second.closed)it->second.expiry=expiry;
  }
  void OnSessionClosed(const char* id,uint32_t len) override {
    std::lock_guard g(mutex);
    if(!id||!len||len>256){failed=true;return;}
    auto it=sessions.find(std::string(id,len));if(it==sessions.end()){failed=true;return;}
    auto& s=it->second;s.closed=true;s.closing=false;s.usable=false;s.messages.clear();
  }
  void SendPlatformChallenge(const char*,uint32_t,const char*,uint32_t) override {failed=true;}
  void EnableOutputProtection(uint32_t) override {failed=true;}
  void QueryOutputProtectionStatus() override {
    std::lock_guard g(mutex);if(++query_count>64) failed=true;
  }
  void OnDeferredInitializationDone(cdm::StreamType,cdm::Status) override {failed=true;}
  cdm::FileIO* CreateFileIO(cdm::FileIOClient*) override {failed=true;return nullptr;}
  void RequestStorageId(uint32_t) override {failed=true;}
  void tick(cdm::ContentDecryptionModule_10& c) {
    std::vector<void*> due;unsigned queries=0;
    {std::lock_guard g(mutex);auto now=Clock::now();
      for(auto it=timers.begin();it!=timers.end();)if(it->deadline<=now){due.push_back(it->context);it=timers.erase(it);}else ++it;
      queries=query_count-query_done;query_done=query_count;
    }
    for(unsigned i=0;i<queries&&!failed;++i)c.OnQueryOutputProtectionStatus(cdm::kQueryFailed,0,0);
    for(auto x:due)if(!failed)c.TimerExpired(x);
  }
  // Explicit teardown of completed sessions keeps lifetime bounded.
  bool retire(const std::string& id) {
    std::lock_guard g(mutex);auto it=sessions.find(id);
    if(it==sessions.end()||!it->second.closed)return false;
    for(auto& [p,v]:pending)if(v.id==id)return false;
    sessions.erase(it);return true;
  }
  // Consume completed promises and queued opaque messages without retaining them.
  bool take_result(uint32_t p,bool& ok,std::string& id) {
    std::lock_guard g(mutex);auto it=results.find(p);if(it==results.end())return false;
    ok=it->second;id.clear();if(auto c=created.find(p);c!=created.end()){id=std::move(c->second);created.erase(c);}
    results.erase(it);return true;
  }
  bool take_message(const std::string& id,Message& out) {
    std::lock_guard g(mutex);auto it=sessions.find(id);
    if(it==sessions.end()||it->second.messages.empty())return false;
    out=std::move(it->second.messages.front());it->second.messages.pop_front();return true;
  }
};
}
