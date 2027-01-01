// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef R24_PCM_SINK_H
#define R24_PCM_SINK_H
#include <stdint.h>
#include <stddef.h>
typedef struct _snd_pcm Pcm;
typedef struct {
    void *lib;
    Pcm *pcm;
    int (*close)(Pcm *);
    int (*drain)(Pcm *);
    int (*recover)(Pcm *,int,int);
    long (*write)(Pcm *,const void *,unsigned long);
    uint64_t frames, reported;
} Sink;
int sink_open(Sink *s);
int sink_submit(Sink *s,const int16_t *samples,size_t count);
int sink_finish(Sink *s);
void sink_close(Sink *s);
#endif
