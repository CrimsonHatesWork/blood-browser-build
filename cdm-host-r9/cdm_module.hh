// SPDX-License-Identifier: GPL-3.0-or-later
// Small native module lifetime adapter for the pinned public Chromium CDM ABI.
// Design follows Chromium's split module / wrapper ownership, without linking
// its renderer, base task runner or media stack. Only stable ABI 10 is
// implemented against the currently pinned header. No license or media path.
#pragma once
#include "content_decryption_module.h"
#include <dlfcn.h>
#include <filesystem>
#include <exception>
#include <string_view>
#include <limits>
#include <thread>

class CdmModule final {
 public:
  using Interface = cdm::ContentDecryptionModule_10;
  static_assert(Interface::kIsStable);
  explicit CdmModule(const std::filesystem::path& path)
      : owner_(std::this_thread::get_id()), handle_(dlopen(path.c_str(),RTLD_NOW|RTLD_LOCAL)) {
    if (!handle_) return;
    init_=symbol<decltype(&INITIALIZE_CDM_MODULE)>("InitializeCdmModule_4");
    deinit_=symbol<decltype(&DeinitializeCdmModule)>("DeinitializeCdmModule");
    create_=symbol<decltype(&CreateCdmInstance)>("CreateCdmInstance");
    version_=symbol<decltype(&GetCdmVersion)>("GetCdmVersion");
  }
  ~CdmModule() { close(); }
  CdmModule(const CdmModule&)=delete;
  CdmModule& operator=(const CdmModule&)=delete;
  CdmModule(CdmModule&&)=delete;
  CdmModule& operator=(CdmModule&&)=delete;
  bool loaded() const {return handle_!=nullptr;}
  bool ready() const {return handle_ && init_ && deinit_ && create_ && version_;}
  // A single instance is sufficient for the isolated initialization/fixture
  // probe. Never cast one CDM interface version to a different vtable type.
  Interface* create(std::string_view system, GetCdmHostFunc get, void* data) {
    if (!on_owner() || !ready() || initialized_ || !get || !data || system.empty() ||
        system.size()>std::numeric_limits<uint32_t>::max()) return nullptr;
    init_();
    initialized_=true;
    instance_=static_cast<Interface*>(create_(Interface::kVersion,system.data(),
                  static_cast<uint32_t>(system.size()),get,data));
    return instance_;
  }
  // Host must outlive the module. Destroy CDM before module deinit and dlclose.
  void close() noexcept {
    // The ABI belongs to the owning sequence; destruction elsewhere indicates
    // a programming error. Do not call into the CDM on a foreign thread.
    if (!on_owner()) std::terminate();
    if (instance_) {instance_->Destroy();instance_=nullptr;}
    if (initialized_) {deinit_();initialized_=false;}
    if (handle_) {dlclose(handle_);handle_=nullptr;}
  }
 private:
  bool on_owner() const {return owner_==std::this_thread::get_id();}
  template<class T> T symbol(const char* name) const {return reinterpret_cast<T>(dlsym(handle_,name));}
  const std::thread::id owner_;
  void* handle_=nullptr;
  decltype(&INITIALIZE_CDM_MODULE) init_=nullptr;
  decltype(&DeinitializeCdmModule) deinit_=nullptr;
  decltype(&CreateCdmInstance) create_=nullptr;
  decltype(&GetCdmVersion) version_=nullptr;
  Interface* instance_=nullptr;
  bool initialized_=false;
};
