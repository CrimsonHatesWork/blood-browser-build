// SPDX-License-Identifier: GPL-3.0-or-later
// Initialization only: no media/session requests, no keys or server traffic.
#include "content_decryption_module.h"
#include <atomic>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <filesystem>
#include <iostream>
#include <memory>
#include <mutex>
#include <new>
#include <string_view>
#include <thread>
#include <vector>

using Clock = std::chrono::steady_clock;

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
  void OnResolveNewSessionPromise(uint32_t, const char*, uint32_t) override { unsupported("OnResolveNewSessionPromise"); }
  void OnResolvePromise(uint32_t) override { unsupported("OnResolvePromise"); }
  void OnRejectPromise(uint32_t, cdm::Exception, uint32_t, const char*, uint32_t) override { unsupported("OnRejectPromise"); }
  void OnSessionMessage(const char*, uint32_t, cdm::MessageType, const char*, uint32_t) override { unsupported("OnSessionMessage"); }
  void OnSessionKeysChange(const char*, uint32_t, bool, const cdm::KeyInformation*, uint32_t) override { unsupported("OnSessionKeysChange"); }
  void OnExpirationChange(const char*, uint32_t, cdm::Time) override { unsupported("OnExpirationChange"); }
  void OnSessionClosed(const char*, uint32_t) override { unsupported("OnSessionClosed"); }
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
  const bool fixture = mode == "--abi-fixture";
  if (!fixture && mode != "--licensed-cdm") return fail("unknown mode");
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
  instance->Destroy();
  deinit();
  if (host.unexpected || host.result != 1 || host.allocated != 0) return fail("initialization failed or requested unsupported host service");
  std::cout << "{\"initialized\":true,\"fixture\":" << (fixture ? "true" : "false")
            << ",\"abi\":10,\"outputProtectionVerified\":false,\"playbackVerified\":false,\"widevineVerified\":false}\n";
}
