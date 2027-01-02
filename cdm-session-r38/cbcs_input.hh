#pragma once
#include "content_decryption_module.h"
#include <vector>
#include <array>
#include <stdexcept>
namespace r38 {
// Owns sample metadata and supplies the public CDM ABI descriptor.
// No implementation or claim of decryption; callers retain this during use.
struct CbcsSample {
  std::vector<uint8_t> bytes;
  std::array<uint8_t,16> key_id{},iv{};
  std::vector<cdm::SubsampleEntry> subsamples;
  cdm::Pattern pattern{0,0};
  int64_t pts=0;
  cdm::InputBuffer_2 input() const {
    if(bytes.empty()||bytes.size()>8*1024*1024||subsamples.size()>4096||
       pattern.crypt_byte_block>15||pattern.skip_byte_block>15||
       (!pattern.crypt_byte_block&&pattern.skip_byte_block))
      throw std::runtime_error("invalid CBCS metadata");
    uint64_t sum=0;
    for(const auto& s:subsamples){sum+=uint64_t(s.clear_bytes)+s.cipher_bytes;if(sum>bytes.size())throw std::runtime_error("subsample overflow");}
    if(!subsamples.empty()&&sum!=bytes.size())throw std::runtime_error("subsample length mismatch");
    cdm::InputBuffer_2 b{};
    b.data=bytes.data();b.data_size=bytes.size();b.encryption_scheme=cdm::EncryptionScheme::kCbcs;
    b.key_id=key_id.data();b.key_id_size=key_id.size();b.iv=iv.data();b.iv_size=iv.size();
    b.subsamples=subsamples.empty()?nullptr:subsamples.data();b.num_subsamples=subsamples.size();
    b.pattern=pattern;b.timestamp=pts;return b;
  }
};
}
