// SPDX-License-Identifier: GPL-3.0-or-later
// Fictional ABI fixture; synthetic sessions only, never decrypts.
#include "content_decryption_module.h"
#include <string_view>
#include <cstdlib>

namespace { bool initialized=false; unsigned instances=0; }

class Fixture final : public cdm::ContentDecryptionModule_10 {
 public:
  explicit Fixture(cdm::Host_10* host) : host_(host) { ++instances; }
  void Initialize(bool id, bool persistent, bool secure) override {
    if (id || persistent || secure) { host_->OnInitialized(false); return; }
    auto* buffer = host_->Allocate(256);
    if (!buffer) { host_->OnInitialized(false); return; }
    buffer->SetSize(128);
    const bool good = buffer->Capacity() >= 256 && buffer->Size() == 128 && buffer->Data();
    buffer->Destroy();
    auto* excess = host_->Allocate(9 * 1024 * 1024);
    const bool oversized = excess != nullptr;
    if (oversized) { excess->Destroy(); }
    if (!good || oversized) { host_->OnInitialized(false); return; }
    host_->QueryOutputProtectionStatus();
    host_->SetTimer(5, this);
  }
  void TimerExpired(void* context) override { host_->OnInitialized(context == this && protection_failure_); }
  void GetStatusForPolicy(uint32_t id, const cdm::Policy&) override { reject(id); }
  void SetServerCertificate(uint32_t id, const uint8_t*, uint32_t) override { reject(id); }
  void CreateSessionAndGenerateRequest(uint32_t id, cdm::SessionType type, cdm::InitDataType init_type, const uint8_t* data, uint32_t length) override {
    if (open_ || type != cdm::kTemporary || init_type != cdm::kCenc || !test_marker(data,length)) { reject(id); return; }
    open_ = true;
    host_->OnResolveNewSessionPromise(id,"fixture-session",15);
    host_->OnSessionMessage("fixture-session",15,cdm::kLicenseRequest,"TEST",4);
    report_status(cdm::kStatusPending);
  }
  void LoadSession(uint32_t id, cdm::SessionType, const char*, uint32_t) override { reject(id); }
  void UpdateSession(uint32_t id, const char* value, uint32_t size, const uint8_t* data, uint32_t length) override {
    if (!valid(value,size) || updated_ || !test_marker(data,length)) { reject(id); return; }
    updated_ = true;
    host_->OnResolvePromise(id);
    report_status(cdm::kExpired);
    host_->OnExpirationChange("fixture-session",15,100.0);
  }
  void CloseSession(uint32_t id, const char* value, uint32_t size) override {
    if (!valid(value,size) || !updated_) { reject(id); return; }
    open_ = false;
    host_->OnResolvePromise(id);
    host_->OnSessionClosed("fixture-session",15);
  }
  void RemoveSession(uint32_t id, const char*, uint32_t) override { reject(id); }
  cdm::Status Decrypt(const cdm::InputBuffer_2&, cdm::DecryptedBlock*) override { return cdm::kDecryptError; }
  cdm::Status InitializeAudioDecoder(const cdm::AudioDecoderConfig_2&) override { return cdm::kInitializationError; }
  cdm::Status InitializeVideoDecoder(const cdm::VideoDecoderConfig_2&) override { return cdm::kInitializationError; }
  void DeinitializeDecoder(cdm::StreamType) override {}
  void ResetDecoder(cdm::StreamType) override {}
  cdm::Status DecryptAndDecodeFrame(const cdm::InputBuffer_2&, cdm::VideoFrame*) override { return cdm::kDecodeError; }
  cdm::Status DecryptAndDecodeSamples(const cdm::InputBuffer_2&, cdm::AudioFrames*) override { return cdm::kDecodeError; }
  void OnPlatformChallengeResponse(const cdm::PlatformChallengeResponse&) override {}
  void OnQueryOutputProtectionStatus(cdm::QueryResult result, uint32_t, uint32_t) override { protection_failure_ = result == cdm::kQueryFailed; }
  void OnStorageId(uint32_t, const uint8_t*, uint32_t) override {}
  void Destroy() override { if (!initialized || instances!=1) std::abort(); --instances; delete this; }
 private:
  cdm::Host_10* host_;
  bool protection_failure_ = false;
  bool open_ = false;
  bool updated_ = false;
  bool valid(const char* value, uint32_t size) const {
    return open_ && value && std::string_view(value,size) == "fixture-session";
  }
  static bool test_marker(const uint8_t* data, uint32_t length) {
    return data && length == 4 && std::string_view(reinterpret_cast<const char*>(data),length) == "TEST";
  }
  void report_status(cdm::KeyStatus status) {
    const uint8_t marker[]={'F','I','X','T','U','R','E'};
    const cdm::KeyInformation info{marker,sizeof(marker),status,0};
    host_->OnSessionKeysChange("fixture-session",15,false,&info,1);
  }
  void reject(uint32_t id) { host_->OnRejectPromise(id, cdm::kExceptionNotSupportedError, 0, nullptr, 0); }
};

extern "C" {
void INITIALIZE_CDM_MODULE() { if (initialized || instances) std::abort(); initialized=true; }
void DeinitializeCdmModule() { if (!initialized || instances) std::abort(); initialized=false; }
const char* GetCdmVersion() { return "fixture-1"; }
void* CreateCdmInstance(int abi, const char* key, uint32_t size, GetCdmHostFunc get, void* user) {
  if (!initialized || instances || abi != 10 || std::string_view(key, size) != "org.slipmat.abi-test") return nullptr;
  auto* host = static_cast<cdm::Host_10*>(get(10, user));
  return host ? new Fixture(host) : nullptr;
}
}
