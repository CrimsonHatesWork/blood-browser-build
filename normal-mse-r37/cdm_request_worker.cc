// Offline genuine CDM session request diagnostic. No license transport,
// no persistent storage, no media decoding and no payload logging.
#include "cdm_module.hh"
#include <atomic>
#include <algorithm>
#include <chrono>
#include <fstream>
#include <iostream>
#include <mutex>
#include <vector>
#include <string>
#include <thread>
#include <memory>

// A bounded CDM allocation buffer; no media decoding in this worker.
class Buffer final:public cdm::Buffer {
  std::vector<uint8_t> data_;uint32_t size_=0;
 public:
  explicit Buffer(uint32_t n):data_(n){}
  void Destroy() override {delete this;}
  uint32_t Capacity() const override{return static_cast<uint32_t>(data_.size());}
  uint8_t* Data() override{return data_.data();}
  void SetSize(uint32_t n) override{size_=n<=data_.size()?n:0;}
  uint32_t Size() const override{return size_;}
};
using Clock=std::chrono::steady_clock;
class Host:public cdm::Host_10 {
 public:
  std::atomic<int> initialized{0};
  std::atomic<bool> bad{false};
  std::atomic<unsigned> queries{0};
  unsigned replied=0;
  std::mutex lock;
  struct Timer{Clock::time_point at;void* context;};
  std::vector<Timer> timers;
  std::string session,message_session;
  unsigned message_kind=999, message_size=0, reject_exception=999,reject_system=0;
  bool rejected=false,closed=false,close_resolved=false,update_resolved=false,usable=false;
  std::vector<char> request;
  std::vector<uint8_t> usable_key_id;
  void fail(const char* why){bad=true;std::cerr<<"Unsupported host callback: "<<why<<"\n";}
  cdm::Buffer* Allocate(uint32_t n) override {if(n==0||n>1024*1024){fail("Allocate bounds");return nullptr;} try{return new Buffer(n);}catch(...){return nullptr;}}
  void SetTimer(int64_t delay,void* context) override {
    std::lock_guard<std::mutex> g(lock);
    if(delay<0||delay>86400000||timers.size()>=64){fail("Timer limit");return;}
    timers.push_back({Clock::now()+std::chrono::milliseconds(delay),context});
  }
  cdm::Time GetCurrentWallTime() override {return std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();}
  void OnInitialized(bool ok) override {initialized=ok?1:-1;}
  void OnResolveKeyStatusPromise(uint32_t,cdm::KeyStatus) override {fail("OnResolveKeyStatusPromise");}
  void OnResolveNewSessionPromise(uint32_t p,const char* v,uint32_t n) override{
    std::lock_guard<std::mutex> g(lock);
    if(p!=1||!v||!n||n>256||!session.empty()){fail("Session resolution");return;}
    session.assign(v,n);if(!message_session.empty()&&message_session!=session)fail("Session mismatch");
  }
  void OnResolvePromise(uint32_t p) override{
    std::lock_guard<std::mutex> g(lock);
    if(p==3&&!update_resolved)update_resolved=true; else if(p==2&&!close_resolved)close_resolved=true; else fail("Promise resolution");
  }
  void OnRejectPromise(uint32_t p,cdm::Exception e,uint32_t code,const char*,uint32_t) override{
    std::lock_guard<std::mutex> g(lock);
    if((p!=1&&p!=3)||rejected){fail("Unexpected rejection");return;}
    rejected=true;reject_exception=static_cast<unsigned>(e);reject_system=code;
  }
  void OnSessionMessage(const char* v,uint32_t n,cdm::MessageType k,const char* data,uint32_t size) override{
    std::lock_guard<std::mutex> g(lock);
    if(!v||n==0||n>256||!data||size==0||size>1024*1024||message_size){fail("Message bounds/order");return;}
    // Opaque request copied strictly for documented development license service relay.
    request.assign(data,data+size);
    message_session.assign(v,n);message_kind=static_cast<unsigned>(k);message_size=size;
    if(!session.empty()&&message_session!=session)fail("Session mismatch");
  }
  void OnSessionKeysChange(const char* id,uint32_t id_len,bool usable,const cdm::KeyInformation* info,uint32_t n) override{
    std::lock_guard<std::mutex> g(lock);
    if(!id||std::string_view(id,id_len)!=session||n>16||(n&&!info)){fail("Bad key status");return;}
    if(usable) {
      for(uint32_t i=0;i<n;++i) if(info[i].status==cdm::kUsable && info[i].key_id && info[i].key_id_size>0 && info[i].key_id_size<=256){
        usable_key_id.assign(info[i].key_id,info[i].key_id+info[i].key_id_size);
        break;
      }
      this->usable=!usable_key_id.empty();
    }
  }
  void OnExpirationChange(const char*,uint32_t,cdm::Time) override {}
  void OnSessionClosed(const char* v,uint32_t n) override{
    std::lock_guard<std::mutex> g(lock);
    if(!v||n>256||session!=std::string_view(v,n)||closed){fail("Close mismatch");return;}
    closed=true;
  }
  void SendPlatformChallenge(const char*,uint32_t,const char*,uint32_t) override{fail("SendPlatformChallenge");}
  void EnableOutputProtection(uint32_t) override{fail("EnableOutputProtection");}
  void QueryOutputProtectionStatus() override{if(queries.fetch_add(1)>=16)fail("Query limit");}
  void OnDeferredInitializationDone(cdm::StreamType,cdm::Status) override{fail("OnDeferredInitializationDone");}
  cdm::FileIO* CreateFileIO(cdm::FileIOClient*) override{fail("CreateFileIO");return nullptr;}
  void RequestStorageId(uint32_t) override{fail("RequestStorageId");}
  static void* get(int v,void* p){return v==cdm::Host_10::kVersion?static_cast<cdm::Host_10*>(static_cast<Host*>(p)):nullptr;}
  void tick(cdm::ContentDecryptionModule_10& c){
    while(!bad&&replied<queries){++replied;c.OnQueryOutputProtectionStatus(cdm::kQueryFailed,0,0);}
    std::vector<void*> due;
    {std::lock_guard<std::mutex> g(lock);auto now=Clock::now();
    for(auto i=timers.begin();i!=timers.end();)if(i->at<=now){due.push_back(i->context);i=timers.erase(i);}else ++i;}
    for(auto v:due)c.TimerExpired(v);
  }
};
int main(int argc,char** argv){
  if(argc!=2)return 2;
  const std::vector<uint8_t> fixture={0,0,0,86,112,115,115,104,0,0,0,0,237,239,139,169,121,214,74,206,163,200,39,220,213,29,33,237,0,0,0,54,34,46,115,108,105,112,109,97,116,45,108,111,99,97,108,45,115,105,108,101,110,99,101,45,49,49,98,54,56,100,98,49,101,99,57,57,57,52,51,102,49,102,99,102,52,50,49,101,72,227,220,149,155,6};
  Host h;CdmModule m(argv[1]);
  auto* c=m.create("com.widevine.alpha",&Host::get,&h);if(!c)return 3;
  c->Initialize(false,false,false);
  auto until=Clock::now()+std::chrono::seconds(5);
  while(!h.bad&&!h.initialized&&Clock::now()<until){h.tick(*c);std::this_thread::sleep_for(std::chrono::milliseconds(5));}
  h.tick(*c);if(h.bad||h.initialized!=1)return 4;
  // Protocol: ready byte, fixed generated init data, opaque message, close.
  std::cout.put(1);std::cout.flush();
  uint32_t n=0;if(!std::cin.read(reinterpret_cast<char*>(&n),4)||n!=fixture.size())return 5;
  std::vector<uint8_t> supplied(n);if(!std::cin.read(reinterpret_cast<char*>(supplied.data()),n)||supplied!=fixture)return 6;
  c->CreateSessionAndGenerateRequest(1,cdm::kTemporary,cdm::kCenc,supplied.data(),n);
  until=Clock::now()+std::chrono::seconds(5);
  while(!h.bad&&Clock::now()<until){
    {std::lock_guard<std::mutex> g(h.lock);if(h.rejected||(!h.session.empty()&&h.message_size))break;}
    h.tick(*c);std::this_thread::sleep_for(std::chrono::milliseconds(5));
  }
  std::string id;
  {std::lock_guard<std::mutex> g(h.lock);
   if(h.bad||h.rejected||h.session.empty()||h.message_kind!=cdm::kLicenseRequest||h.request.empty())return 7;
   id=h.session;uint32_t len=id.size();std::cout.write(reinterpret_cast<const char*>(&len),4);std::cout.write(id.data(),len);
   len=h.request.size();std::cout.write(reinterpret_cast<const char*>(&len),4);std::cout.write(h.request.data(),len);std::cout.flush();
   std::fill(h.request.begin(),h.request.end(),0);h.request.clear();}
  if(std::cin.get()!='C')return 8;
  c->CloseSession(2,id.data(),static_cast<uint32_t>(id.size()));
  until=Clock::now()+std::chrono::seconds(3);
  while(!h.bad&&Clock::now()<until){
    {std::lock_guard<std::mutex> g(h.lock);if(h.closed&&h.close_resolved)break;}
    h.tick(*c);std::this_thread::sleep_for(std::chrono::milliseconds(5));
  }
  m.close();
  bool ok=h.closed&&h.close_resolved&&!h.bad&&!h.rejected;
  std::cout.put(ok?1:0);std::cout.flush();return ok?0:9;
}
