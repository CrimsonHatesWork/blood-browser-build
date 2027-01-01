// SPDX-License-Identifier: GPL-3.0-or-later
// Local synthetic AAC decoder test. No network, CDM, keys or media export.
// The custom AVIO input accepts only a bounded, forward-only byte stream.
#include <errno.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "pcm_sink.h"
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/mem.h>
#include <libavutil/macros.h>
#include <libavutil/samplefmt.h>

#define LIMIT (8u * 1024u * 1024u)
#define FRAME_LIMIT (48000u * 10u)
typedef struct { size_t read; } Input;
typedef struct { uint64_t samples, frames, output_frames; double peak; Sink sink; } Stats;

static int deny_open(AVFormatContext *s, AVIOContext **pb, const char *url, int flags, AVDictionary **options) {
    (void)s; (void)pb; (void)url; (void)flags; (void)options;
    return AVERROR(EPERM);
}
static int input_read(void *opaque, uint8_t *buf, int size) {
    Input *in = opaque;
    if (size <= 0) return AVERROR(EINVAL);
    if (in->read >= LIMIT) return AVERROR(EFBIG);
    size_t want = (size_t)size;
    if (want > LIMIT - in->read) want = LIMIT - in->read;
    ssize_t n;
    do { n=read(STDIN_FILENO,buf,want); } while(n<0 && errno==EINTR);
    if(n<0)return AVERROR(errno);
    if(n==0)return AVERROR_EOF;
    in->read+=(size_t)n;
    return (int)n;
}

// Only the known 48 kHz mono, float-planar synthetic fixture is supported.
// In a real player a bounded PCM sink would replace this stats callback.
static int write_silence_fixture(Stats *stats, const float *pcm, int count) {
    for(int off=0;off<count;) {
        size_t n=(size_t)(count-off);
        if(n>1024)n=1024;
        int16_t out[1024];
        for(size_t i=0;i<n;i++)out[i]=(int16_t)lrintf(pcm[off+i]*32768.0f);
        if(sink_submit(&stats->sink,out,n)<0)return AVERROR(EIO);
        off+=(int)n;stats->output_frames+=n;
    }
    return 0;
}
static int drain(AVCodecContext *decoder, AVFrame *frame, Stats *stats) {
    for (;;) {
        int r = avcodec_receive_frame(decoder, frame);
        if (r == AVERROR(EAGAIN) || r == AVERROR_EOF) return r;
        if (r < 0) return r;
        if (frame->sample_rate != 48000 || frame->ch_layout.nb_channels != 1 ||
            frame->format != AV_SAMPLE_FMT_FLTP || frame->nb_samples <= 0 ||
            (uint64_t)frame->nb_samples > FRAME_LIMIT - stats->samples ||
            !frame->extended_data || !frame->extended_data[0]) {
            av_frame_unref(frame);
            return AVERROR_INVALIDDATA;
        }
        const float *pcm = (const float *)frame->extended_data[0];
        for (int n = 0; n < frame->nb_samples; n++) {
            double a = fabs((double)pcm[n]);
            if (!isfinite(a)) { av_frame_unref(frame); return AVERROR_INVALIDDATA; }
            if (a > stats->peak) stats->peak = a;
        }
        if (stats->peak > 0.00001 || write_silence_fixture(stats,pcm,frame->nb_samples) < 0) {
            av_frame_unref(frame);
            return AVERROR_INVALIDDATA;
        }
        stats->samples += (uint64_t)frame->nb_samples;
        stats->frames++;
        av_frame_unref(frame);
    }
}

int main(void) {
    Input input = {0};
    Stats stats = {0};
    int result = 1;
    AVFormatContext *format = avformat_alloc_context();
    uint8_t *buffer = av_malloc(4096);
    AVIOContext *io = buffer ? avio_alloc_context(buffer, 4096, 0, &input, input_read, NULL, NULL) : NULL;
    AVCodecContext *decoder = NULL;
    AVPacket *packet = av_packet_alloc();
    AVFrame *frame = av_frame_alloc();
    if (!format || !io || !packet || !frame) goto done;
    if(sink_open(&stats.sink)<0)goto done;
    format->pb = io;
    format->io_open = deny_open;
    format->flags |= AVFMT_FLAG_CUSTOM_IO;
    format->probesize = 2048;
    format->max_analyze_duration = 0;
    const AVInputFormat *mp4 = av_find_input_format("mov");
    // The validated fragmented initialization segment supplies codec parameters.
    // Do not scan forward for stream info or wait for complete input.
    if (!mp4 || avformat_open_input(&format, NULL, mp4, NULL) < 0) goto done;
    if (format->nb_streams != 1) goto done;
    const AVCodecParameters *params = format->streams[0]->codecpar;
    if (params->codec_type != AVMEDIA_TYPE_AUDIO || params->codec_id != AV_CODEC_ID_AAC ||
        params->codec_tag != MKTAG('m','p','4','a') ||
        params->sample_rate != 48000 || params->ch_layout.nb_channels != 1) goto done;
    const AVCodec *codec = avcodec_find_decoder(AV_CODEC_ID_AAC);
    if (!codec) goto done;
    decoder = avcodec_alloc_context3(codec);
    if (!decoder || avcodec_parameters_to_context(decoder, params) < 0 ||
        avcodec_open2(decoder, codec, NULL) < 0) goto done;
    for (;;) {
        int r = av_read_frame(format, packet);
        if (r == AVERROR_EOF) break;
        size_t side_size = 0;
        if (r < 0 || packet->stream_index != 0 ||
            av_packet_get_side_data(packet, AV_PKT_DATA_ENCRYPTION_INFO, &side_size) ||
            av_packet_get_side_data(packet, AV_PKT_DATA_ENCRYPTION_INIT_INFO, &side_size)) goto done;
        r = avcodec_send_packet(decoder, packet);
        av_packet_unref(packet);
        if (r < 0 || drain(decoder, frame, &stats) != AVERROR(EAGAIN)) goto done;
    }
    if (avcodec_send_packet(decoder, NULL) < 0 ||
        drain(decoder, frame, &stats) != AVERROR_EOF) goto done;
    // 4 seconds with at most two AAC frame lengths of encoder padding.
    if (stats.samples < 192000 || stats.samples > 194048 || stats.peak > 0.00001) goto done;
    if(stats.output_frames!=stats.samples||sink_finish(&stats.sink)<0)goto done;
    result = 0;
done:
    sink_close(&stats.sink);
    av_packet_free(&packet);
    av_frame_free(&frame);
    avcodec_free_context(&decoder);
    if (format) avformat_close_input(&format);
    if (io) { av_freep(&io->buffer); avio_context_free(&io); }
    else av_free(buffer);
    if (result) fprintf(stderr, "synthetic AAC fixture rejected or decoding failed\n");
    return result;
}
