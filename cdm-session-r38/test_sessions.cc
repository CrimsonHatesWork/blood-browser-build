#include "session_host.hh"
#include "cbcs_input.hh"
#include <cassert>
#include <iostream>
#include <thread>
using namespace r38;
struct Block final:cdm::DecryptedBlock {
  cdm::Buffer* b=nullptr;int64_t t=0;
  ~Block(){if(b)b->Destroy();}
  void SetDecryptedBuffer(cdm::Buffer* x)override{if(b)b->Destroy();b=x;}
  cdm::Buffer* DecryptedBuffer()override{return b;}
  void SetTimestamp(int64_t x)override{t=x;}
  int64_t Timestamp()const override{return t;}
};
template<class F> void wait(Host& h,cdm::ContentDecryptionModule_10& c,F f) {
  auto deadline=Clock::now()+std::chrono::seconds(5);
  while(!h.failed&&Clock::now()<deadline){h.tick(c);if(f())return;std::this_thread::sleep_for(std::chrono::milliseconds(5));}
  throw std::runtime_error("CDM callback failed or timed out");
}
void unit() {
  CbcsSample s;s.bytes.resize(64);s.subsamples={{16,48}};s.pattern={1,9};s.pts=123;
  auto b=s.input();assert(b.encryption_scheme==cdm::EncryptionScheme::kCbcs&&b.pattern.skip_byte_block==9&&b.iv_size==16&&b.timestamp==123);
  for(auto bad:std::vector<cdm::Pattern>{{0,9},{16,0},{1,16}}){
    s.pattern=bad;bool reject=false;try{s.input();}catch(...){reject=true;}assert(reject);
  }
  s.pattern={0,0};s.subsamples={{16,49}};bool reject=false;try{s.input();}catch(...){reject=true;}assert(reject);
  s.subsamples={{16,47}};reject=false;try{s.input();}catch(...){reject=true;}assert(reject);
  Host h;auto p1=h.begin(Operation::create),p2=h.begin(Operation::create);
  h.OnSessionMessage("one",3,cdm::kLicenseRequest,"x",1);
  h.OnResolveNewSessionPromise(p2,"two",3);h.OnResolveNewSessionPromise(p1,"one",3);
  h.OnSessionMessage("two",3,cdm::kLicenseRequest,"y",1);
  h.OnSessionMessage("one",3,cdm::kLicenseRenewal,"r",1);
  h.OnExpirationChange("one",3,12345);
  h.OnSessionMessage("two",3,cdm::kLicenseRenewal,"s",1);
  Message m;assert(h.take_message("one",m)&&m.kind==cdm::kLicenseRequest&&m.bytes[0]=='x');
  assert(h.take_message("two",m)&&m.bytes[0]=='y');
  assert(h.take_message("one",m)&&m.kind==cdm::kLicenseRenewal&&m.bytes[0]=='r');
  assert(h.take_message("two",m)&&m.kind==cdm::kLicenseRenewal&&m.bytes[0]=='s');
  bool ok;std::string id;assert(h.take_result(p1,ok,id)&&ok&&id=="one");
  assert(h.take_result(p2,ok,id)&&ok&&id=="two");
  assert(h.sessions.at("one").expiry==12345&&h.sessions.at("two").expiry==0);
  auto u=h.begin(Operation::update,"one");h.OnResolvePromise(u);assert(h.take_result(u,ok,id)&&ok);
  auto c=h.begin(Operation::close,"one");h.OnSessionClosed("one",3);h.OnResolvePromise(c);
  assert(h.take_result(c,ok,id)&&ok);assert(h.retire("one"));assert(!h.sessions.at("two").closed);
  assert(!h.failed);
  std::cout<<"PASS CBCS metadata bounds; simulated interleaved renewal, update, session close\n";
}
void real(const char* path) {
  Host h;CdmModule module(path);auto* c=module.create("com.widevine.alpha",&Host::get,&h);
  if(!c)throw std::runtime_error("CDM load failed");
  c->Initialize(false,false,false);wait(h,*c,[&]{return h.initialized!=0;});
  assert(h.initialized==1);
  // Synthetic generated PSSH from a local silent fixture. No service requests.
  const std::vector<uint8_t> fixture={0,0,0,86,112,115,115,104,0,0,0,0,237,239,139,169,121,214,74,206,163,200,39,220,213,29,33,237,0,0,0,54,34,46,115,108,105,112,109,97,116,45,108,111,99,97,108,45,115,105,108,101,110,99,101,45,49,49,98,54,56,100,98,49,101,99,57,57,57,52,51,102,49,102,99,102,52,50,49,101,72,227,220,149,155,6};
  auto p1=h.create(*c,fixture),p2=h.create(*c,fixture);
  std::string a,b;bool ok=false;Message m;
  wait(h,*c,[&]{return h.take_result(p1,ok,a);});assert(ok&&!a.empty());
  wait(h,*c,[&]{return h.take_result(p2,ok,b);});assert(ok&&!b.empty()&&a!=b);
  wait(h,*c,[&]{return h.take_message(a,m);});assert(m.kind==cdm::kLicenseRequest&&!m.bytes.empty());
  wait(h,*c,[&]{return h.take_message(b,m);});assert(m.kind==cdm::kLicenseRequest&&!m.bytes.empty());
  CbcsSample s;s.bytes.resize(64);s.key_id.fill(0x35);s.iv.fill(0x12);s.pattern={1,0};s.subsamples={{0,64}};
  Block output;auto status=c->Decrypt(s.input(),&output);
  if(status!=cdm::kNoKey) throw std::runtime_error("expected CBCS no-key status, got "+std::to_string(status));
  auto close1=h.close(*c,a);std::string ignored;
  wait(h,*c,[&]{return h.take_result(close1,ok,ignored);});assert(ok);
  wait(h,*c,[&]{std::lock_guard g(h.mutex);return h.sessions.at(a).closed;});assert(h.retire(a));
  {std::lock_guard g(h.mutex);assert(!h.sessions.at(b).closed);}
  auto close2=h.close(*c,b);wait(h,*c,[&]{return h.take_result(close2,ok,ignored);});assert(ok);
  wait(h,*c,[&]{std::lock_guard g(h.mutex);return h.sessions.at(b).closed;});assert(h.retire(b));
  module.close();
  assert(!h.failed);
  std::cout<<"PASS genuine CDM: two concurrent sessions, two requests, CBCS no-key status, isolated close; no licence or media fetched\n";
}
int main(int argc,char** argv){try{unit();if(argc==2)real(argv[1]);else if(argc!=1)return 2;}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
