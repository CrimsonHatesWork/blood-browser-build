// SPDX-License-Identifier: GPL-3.0-or-later
// Initialization and synthetic ABI fixture lifecycle only. No real license requests or media.
#include "content_decryption_module.h"
#include <atomic>
#include <bit>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <filesystem>
#include <iostream>
#include <memory>
#include <mutex>
#include <new>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

using Clock = std::chrono::steady_clock;
#ifdef R13_COORDINATOR
#include "event_queue.hh"
extern "C" {
  void* r13_fixture_create();
  bool r13_fixture_issue(void*,uint32_t,uint32_t,const uint8_t*,uint32_t);
  bool r13_fixture_event(void*,uint32_t,uint32_t,const uint8_t*,uint32_t,const uint8_t*,uint32_t);
  bool r13_fixture_completed(void*);
  void r13_fixture_destroy(void*);
}
#endif

// The probe must never report a capability that it has not verified. All
// requests outside initialization fail the probe, rather than supplying fake
// output protection, device identifiers or persistent state.
class BoundedBuffer final : public cdm::Buffer {
 public:
  BoundedBuffer(uint32_t capacity, std::atomic<uint64_t>& used, std::atomic<bool>& invalid)
      : bytes_(new uint8_t[capacity]{}), capacity_(capacity), used_(used), invalid_(invalid) {}
  ~BoundedBuffer() override { used_.fetch_sub(capacity_); }
  void Destroy() override { delete this; }
  uint32_t Capacity() const override { return capacity_; }
  uint8_t* Data() override { return bytes_.get(); }
  void SetSize(uint32_t size) override {
    if (size > capacity_) { invalid_ = true; return; }
    size_ = size;
  }
  uint32_t Size() const override { return size_; }
 private:
  std::unique_ptr<uint8_t[]> bytes_;
  uint32_t capacity_;
  uint32_t size_ = 0;
  std::atomic<uint64_t>& used_;
  std::atomic<bool>& invalid_;
};

class Host final : public cdm::Host_10 {
 public:
  std::atomic<int> result{0};
  std::atomic<bool> unexpected{false};
  std::atomic<uint64_t> allocated{0};
  std::atomic<unsigned> protection_queries{0};
  std::atomic<unsigned> protection_replies{0};
  struct Timer { Clock::time_point due; void* context; };
  std::mutex lock;
  // Only enabled by the non-decrypting test fixture mode.
  bool session_test = false;
#ifdef R13_COORDINATOR
  void* coordinator = nullptr;
  CdmEventQueue queue;
  ~Host() { r13_fixture_destroy(coordinator); }
  // Called with event_lock held by the CDM callback. Do not call Rust or
  // re-enter the CDM on this stack. Queue copies of bounded opaque data.
  void forward(uint32_t code,uint32_t promise,const char* id=nullptr,uint32_t id_len=0,
      const char* data=nullptr,uint32_t data_len=0) {
    if (!coordinator || !queue.push(code,promise,id,id_len,data,data_len))
      unsupported("CDM event queue rejected callback");
  }
  // Called on the owning host thread after CDM entry points return.
  void drain_events() {
    std::deque<CdmEvent> events;
    {
      std::lock_guard<std::mutex> guard(event_lock);
      events = queue.take();
    }
    for (const auto& event : events) {
      if (!coordinator || !r13_fixture_event(coordinator,event.code,event.promise,
          event.peer.data(),static_cast<uint32_t>(event.peer.size()),
          event.payload.data(),static_cast<uint32_t>(event.payload.size()))) {
        unsupported("Rust fixture coordinator rejected event");
        return;
      }
    }
  }
#endif
  std::mutex event_lock;
  std::string session;
  unsigned stage = 0;
  unsigned rejections = 0;
  unsigned status_events = 0;
  unsigned expiration_events = 0;
  bool matching_session(const char* value, uint32_t size) const {
    return value && size <= 256 && !session.empty() && std::string_view(value, size) == session;
  }
  std::vector<Timer> timers;

  void unsupported(const char* operation) {
    unexpected = true;
    std::cerr << "CDM host request not implemented: " << operation << '\n';
  }
  cdm::Buffer* Allocate(uint32_t capacity) override {
    constexpr uint64_t one = 1 * 1024 * 1024;
    constexpr uint64_t total = 8 * one;
    if (!capacity || capacity > one) { std::cerr << "CDM buffer allocation denied by size cap\n"; return nullptr; }
    auto used = allocated.load();
    do {
      if (used > total - capacity) { std::cerr << "CDM buffer allocation denied by aggregate cap\n"; return nullptr; }
    } while (!allocated.compare_exchange_weak(used, used + capacity));
    try { return new BoundedBuffer(capacity, allocated, unexpected); }
    catch (const std::bad_alloc&) { allocated.fetch_sub(capacity); return nullptr; }
  }
  void SetTimer(int64_t delay, void* context) override {
    std::lock_guard<std::mutex> guard(lock);
    if (delay < 0 || delay > 86400000 || timers.size() >= 64) {
      unsupported("timer outside bounds");
      return;
    }
    timers.push_back({Clock::now() + std::chrono::milliseconds(delay), context});
  }
  cdm::Time GetCurrentWallTime() override {
    return std::chrono::duration<double>(
        std::chrono::system_clock::now().time_since_epoch()).count();
  }
  void OnInitialized(bool ok) override {
    std::cerr << "CDM OnInitialized: " << (ok ? "success" : "failure") << '\n';
    int pending = 0;
    if (!result.compare_exchange_strong(pending, ok ? 1 : -1)) unsupported("duplicate initialization callback");
  }
  void OnResolveKeyStatusPromise(uint32_t, cdm::KeyStatus) override { unsupported("OnResolveKeyStatusPromise"); }
  void OnResolveNewSessionPromise(uint32_t promise, const char* value, uint32_t size) override {
    std::lock_guard<std::mutex> guard(event_lock);
    if (!session_test || stage != 0 || promise != 1 || !value || !size || size > 256) {
      unsupported("unexpected session promise"); return;
    }
    session.assign(value, size);
    stage = 1;
#ifdef R13_COORDINATOR
    forward(1,promise,value,size);
#endif
  }
  void OnSessionMessage(const char* value, uint32_t size, cdm::MessageType kind, const char* data, uint32_t length) override {
    std::lock_guard<std::mutex> guard(event_lock);
    if (!session_test || stage != 1 || !matching_session(value,size) ||
        kind != cdm::kLicenseRequest || !data || length != 4 || std::string_view(data,length) != "TEST") {
      unsupported("unexpected fixture message"); return;
    }
    stage = 2;
#ifdef R13_COORDINATOR
    forward(2,0,value,size,data,length);
#endif
  }
  void OnResolvePromise(uint32_t promise) override {
    std::lock_guard<std::mutex> guard(event_lock);
    if (!session_test) { unsupported("unexpected resolve promise"); return; }
    if (promise == 2 && stage == 2) stage = 3;
    else if (promise == 4 && stage == 4) stage = 5;
    else { unsupported("out of order promise"); return; }
#ifdef R13_COORDINATOR
    forward(3,promise);
#endif
  }
  void OnRejectPromise(uint32_t promise, cdm::Exception error, uint32_t, const char*, uint32_t) override {
    std::lock_guard<std::mutex> guard(event_lock);
    if (!session_test || promise != 3 || stage != 3 || error != cdm::kExceptionNotSupportedError) {
      unsupported("unexpected reject promise"); return;
    }
    ++rejections;
    stage = 4;
#ifdef R13_COORDINATOR
    forward(4,promise);
#endif
  }
  void OnSessionKeysChange(const char* value, uint32_t size, bool usable, const cdm::KeyInformation* info, uint32_t count) override {
    std::lock_guard<std::mutex> guard(event_lock);
    // This mode is fixture-only; never claim a usable key or real provider.
    if (!session_test || !matching_session(value,size) || usable || !info || count!=1 ||
        !info[0].key_id || info[0].key_id_size!=7 || info[0].system_code!=0 ||
        std::string_view(reinterpret_cast<const char*>(info[0].key_id),7)!="FIXTURE" ||
        !((stage==2 && status_events==0 && info[0].status==cdm::kStatusPending) ||
          (stage==3 && status_events==1 && info[0].status==cdm::kExpired))) {
      unsupported("unexpected fixture key status"); return;
    }
    ++status_events;
#ifdef R13_COORDINATOR
    char payload[8] = {static_cast<char>(status_events)};
    std::memcpy(payload+1,info[0].key_id,7);
    forward(6,0,value,size,payload,sizeof(payload));
#endif
  }
  void OnExpirationChange(const char* value, uint32_t size, cdm::Time expiry) override {
    std::lock_guard<std::mutex> guard(event_lock);
    if (!session_test || !matching_session(value,size) || stage!=3 || expiration_events!=0 || expiry!=100.0) {
      unsupported("unexpected fixture expiration"); return;
    }
    ++expiration_events;
#ifdef R13_COORDINATOR
    const uint64_t bits = std::bit_cast<uint64_t>(expiry);
    char payload[8];
    for (unsigned i=0;i<8;++i) payload[i]=static_cast<char>((bits>>(8*i))&255);
    forward(7,0,value,size,payload,sizeof(payload));
#endif
  }
  void OnSessionClosed(const char* value, uint32_t size) override {
    std::lock_guard<std::mutex> guard(event_lock);
    if (!session_test || stage != 5 || !matching_session(value,size)) {
      unsupported("unexpected close event"); return;
    }
    stage = 6;
#ifdef R13_COORDINATOR
    forward(5,0,value,size);
#endif
    session.clear();
  }
  bool await_stage(cdm::ContentDecryptionModule_10& instance, unsigned expected) {
    const auto end = Clock::now() + std::chrono::seconds(2);
    while (!unexpected && Clock::now() < end) {
#ifdef R13_COORDINATOR
      drain_events();
      if (unexpected) return false;
#endif
      {
        std::lock_guard<std::mutex> guard(event_lock);
        if (stage == expected) {
#ifdef R13_COORDINATOR
          // A callback may have arrived after drain_events() acquired and
          // released its lock. Drain once more below before returning.
          if (queue.empty()) return true;
#else
          return true;
#endif
        }
        if (stage > expected) return false;
      }
      tick(instance);
      std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    return false;
  }
  std::string session_id() {
    std::lock_guard<std::mutex> guard(event_lock);
    return session;
  }
  bool run_fixture_session(cdm::ContentDecryptionModule_10& instance) {
    // A private, explicitly fictional key system. All bytes are test markers,
    // never a real license, encrypted media, or cryptographic key.
    const uint8_t marker[] = {'T','E','S','T'};
#ifdef R13_COORDINATOR
    coordinator = r13_fixture_create();
    if (!coordinator || !r13_fixture_issue(coordinator,1,1,marker,sizeof(marker))) return false;
#endif
    instance.CreateSessionAndGenerateRequest(1, cdm::kTemporary, cdm::kCenc, marker, sizeof(marker));
    if (!await_stage(instance,2)) return false;
    const auto id = session_id();
    const auto length = static_cast<uint32_t>(id.size());
#ifdef R13_COORDINATOR
    if (!r13_fixture_issue(coordinator,2,2,marker,sizeof(marker))) return false;
#endif
    instance.UpdateSession(2,id.data(),length,marker,sizeof(marker));
    if (!await_stage(instance,3)) return false;
    // A second update must reject; unlike removing a temporary session,
    // this also exercises the coordinator's supported operation state machine.
#ifdef R13_COORDINATOR
    if (!r13_fixture_issue(coordinator,2,3,marker,sizeof(marker))) return false;
#endif
    instance.UpdateSession(3,id.data(),length,marker,sizeof(marker));
    if (!await_stage(instance,4)) return false;
#ifdef R13_COORDINATOR
    if (!r13_fixture_issue(coordinator,3,4,nullptr,0)) return false;
#endif
    instance.CloseSession(4,id.data(),length);
    const bool ok = await_stage(instance,6) && rejections == 1 && status_events == 2 && expiration_events == 1 && session_id().empty();
#ifdef R13_COORDINATOR
    return ok && r13_fixture_completed(coordinator);
#else
    return ok;
#endif
  }
  void SendPlatformChallenge(const char*, uint32_t, const char*, uint32_t) override { unsupported("SendPlatformChallenge"); }
  void EnableOutputProtection(uint32_t) override { unsupported("EnableOutputProtection"); }
  void QueryOutputProtectionStatus() override {
    // The isolated probe has no trustworthy display/HDCP information.
    // Queue an honest failure response, never claim protection was enabled.
    if (protection_queries.fetch_add(1) >= 16) unsupported("excessive output-protection queries");
  }
  void OnDeferredInitializationDone(cdm::StreamType, cdm::Status) override { unsupported("OnDeferredInitializationDone"); }
  cdm::FileIO* CreateFileIO(cdm::FileIOClient*) override { unsupported("CreateFileIO"); return nullptr; }
  void RequestStorageId(uint32_t) override { unsupported("RequestStorageId"); }

  static void* get(int version, void* opaque) {
    return version == cdm::Host_10::kVersion
        ? static_cast<cdm::Host_10*>(static_cast<Host*>(opaque)) : nullptr;
  }

  void tick(cdm::ContentDecryptionModule_10& instance) {
    const auto requested = protection_queries.load();
    while (!unexpected && protection_replies.load() < requested) {
      ++protection_replies;
      std::cerr << "CDM output-protection query: unavailable, returning kQueryFailed\n";
      instance.OnQueryOutputProtectionStatus(cdm::kQueryFailed, 0, 0);
    }
    std::vector<void*> ready;
    {
      std::lock_guard<std::mutex> guard(lock);
      const auto now = Clock::now();
      for (auto it = timers.begin(); it != timers.end();) {
        if (it->due <= now) { ready.push_back(it->context); it = timers.erase(it); }
        else ++it;
      }
    }
    for (void* context : ready) instance.TimerExpired(context);
  }
};

struct Library {
  void* handle;
  explicit Library(const std::filesystem::path& path)
      : handle(dlopen(path.c_str(), RTLD_NOW | RTLD_LOCAL)) {}
  ~Library() { if (handle) dlclose(handle); }
  Library(const Library&) = delete;
  Library& operator=(const Library&) = delete;
  template<class T> T symbol(const char* name) {
    return reinterpret_cast<T>(dlsym(handle, name));
  }
};

int fail(const char* reason) {
  std::cout << "{\"initialized\":false,\"playbackVerified\":false,\"reason\":\"" << reason << "\"}\n";
  return 1;
}

int main(int argc, char** argv) {
  if (argc != 3) return fail("expected mode and authorized CDM path");
  const std::string_view mode(argv[1]);
  const bool session_test = mode == "--session-fixture";
  const bool fixture = mode == "--abi-fixture" || session_test;
  if (!fixture && mode != "--licensed-cdm") return fail("unknown mode");
#ifdef R13_COORDINATOR
  if (!session_test) return fail("Rust adapter is fixture-only");
#endif
  std::error_code error;
  const auto path = std::filesystem::canonical(argv[2], error);
  if (error || !std::filesystem::is_regular_file(path, error)) return fail("CDM is not a regular file");
  Library library(path);
  if (!library.handle) return fail("loader rejected CDM");
  const auto init = library.symbol<decltype(&INITIALIZE_CDM_MODULE)>("InitializeCdmModule_4");
  const auto deinit = library.symbol<decltype(&DeinitializeCdmModule)>("DeinitializeCdmModule");
  const auto create = library.symbol<decltype(&CreateCdmInstance)>("CreateCdmInstance");
  const auto version = library.symbol<decltype(&GetCdmVersion)>("GetCdmVersion");
  if (!init || !deinit || !create || !version) return fail("required ABI symbols absent");

  Host host;
  host.session_test = session_test;
  init();
  const std::string_view key_system = fixture ? "org.slipmat.abi-test" : "com.widevine.alpha";
  auto* instance = static_cast<cdm::ContentDecryptionModule_10*>(
      create(cdm::ContentDecryptionModule_10::kVersion, key_system.data(),
             static_cast<uint32_t>(key_system.size()), &Host::get, &host));
  if (!instance) { deinit(); return fail("CDM rejected interface or key system"); }
  instance->Initialize(false, false, false);
  const auto deadline = Clock::now() + std::chrono::seconds(5);
  while (!host.result && !host.unexpected && Clock::now() < deadline) {
    host.tick(*instance);
    std::this_thread::sleep_for(std::chrono::milliseconds(5));
  }
  // Initialization can resolve synchronously after requesting output status.
  // Deliver any queued honest replies before destroying the instance.
  for (unsigned i=0; i<16 && !host.unexpected && host.protection_replies < host.protection_queries; ++i)
    host.tick(*instance);
  if (host.protection_replies != host.protection_queries) host.unexpected = true;
  std::cerr << "CDM init callback state=" << host.result.load() << ", unsupported=" << host.unexpected.load() << ", outstanding buffer bytes=" << host.allocated.load() << '\n';
  const bool session_ok = !session_test || (host.result == 1 && !host.unexpected && host.run_fixture_session(*instance));
  instance->Destroy();
  deinit();
  if (host.unexpected || host.result != 1 || host.allocated != 0) return fail("initialization failed or requested unsupported host service");
  if (!session_ok) return fail("synthetic session lifecycle failed");
  std::cout << "{\"initialized\":true,\"fixture\":" << (fixture ? "true" : "false")
            << ",\"sessionFixtureVerified\":" << (session_test ? "true" : "false")
            << ",\"abi\":10,\"outputProtectionVerified\":false,\"playbackVerified\":false,\"widevineVerified\":false}\n";
}
