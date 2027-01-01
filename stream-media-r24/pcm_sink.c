// SPDX-License-Identifier: GPL-3.0-or-later
// A bounded, blocking, synthetic-only ALSA null sink. No disk spool.
#include "pcm_sink.h"
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#define FRAME_LIMIT (48000u*10u)
#define BLOCK 1024u
void sink_close(Sink *s) {
    if(s->pcm && s->close) s->close(s->pcm);
    if(s->lib) dlclose(s->lib);
    memset(s,0,sizeof(*s));
}
int sink_open(Sink *s) {
    memset(s,0,sizeof(*s));
    s->lib=dlopen("libasound.so.2",RTLD_NOW|RTLD_LOCAL);
    if(!s->lib) return -1;
    int (*open)(Pcm **,const char *,int,int);
    int (*format)(const char *);
    int (*params)(Pcm *,int,int,unsigned,unsigned,int,unsigned);
#define LOAD(dst,symbol) do { void *p=dlsym(s->lib,symbol); if(!p) goto fail; memcpy(&(dst),&p,sizeof(p)); } while(0)
    LOAD(open,"snd_pcm_open"); LOAD(format,"snd_pcm_format_value");
    LOAD(params,"snd_pcm_set_params");
    LOAD(s->close,"snd_pcm_close"); LOAD(s->drain,"snd_pcm_drain");
    LOAD(s->recover,"snd_pcm_recover"); LOAD(s->write,"snd_pcm_writei");
#undef LOAD
    int f=format("S16_LE"),a=3; /* SND_PCM_ACCESS_RW_INTERLEAVED */
    if(f<0||a<0||open(&s->pcm,"null",0,0)<0||
       params(s->pcm,f,a,1,48000,1,50000)<0) goto fail;
    return 0;
fail:
    sink_close(s);return -1;
}
int sink_submit(Sink *s,const int16_t *samples,size_t count) {
    if(!s->pcm||count>BLOCK||count>FRAME_LIMIT-s->frames) return -1;
    for(size_t i=0;i<count;i++) if(samples[i]!=0) return -1;
    size_t off=0;unsigned retries=0;
    while(off<count) {
        long n=s->write(s->pcm,samples+off,count-off);
        if(n<=0) {
            if(++retries>3||n==0||s->recover(s->pcm,(int)n,1)<0) return -1;
            continue;
        }
        if((unsigned long)n>count-off)return -1;
        off+=(size_t)n;s->frames+=(uint64_t)n;retries=0;
    }
    // Sparse cumulative acknowledgments; no PCM in control messages.
    if(s->frames-s->reported>=8192) {
        s->reported=s->frames;
        printf("progress %llu\n",(unsigned long long)s->frames);
        if(fflush(stdout))return -1;
    }
    return 0;
}
int sink_finish(Sink *s) {
    if(!s->pcm||s->frames<192000||s->frames>194048||s->drain(s->pcm)<0)return -1;
    printf("end %llu\n",(unsigned long long)s->frames);
    return fflush(stdout);
}
