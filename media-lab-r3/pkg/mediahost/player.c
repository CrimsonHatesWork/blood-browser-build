/* Single-owner local-file media host. No network or DRM. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

/* Stable Linux runtime ABIs from libsndfile 1 and ALSA 2. Opaque handles. */
typedef struct SNDFILE_tag SNDFILE;
typedef struct { int64_t frames; int samplerate, channels, format, sections, seekable; } SF_INFO;
typedef struct _snd_pcm snd_pcm_t;
typedef long snd_pcm_sframes_t;
typedef unsigned long snd_pcm_uframes_t;
enum { SFM_READ=0x10, PCM_PLAYBACK=0, PCM_NONBLOCK=1, RW_INTERLEAVED=3, PCM_PREPARED=2 };
enum { EMPTY, READY, PLAYING, PAUSED, ENDED, FAILED };
enum { BLOCK=1024, MAX_CH=2 };
static struct {
    void *sf, *alsa;
    SNDFILE *(*open_fd)(int,int,SF_INFO*,int);
    int (*sf_close)(SNDFILE*);
    int64_t (*readf)(SNDFILE*, int32_t*, int64_t);
    int64_t (*seek)(SNDFILE*, int64_t, int);
    int (*sf_error)(SNDFILE*);
    int (*open)(snd_pcm_t**,const char*,int,int);
    int (*close)(snd_pcm_t*);
    int (*format)(const char*);
    int (*params)(snd_pcm_t*,int,int,unsigned,unsigned,int,unsigned);
    int (*prepare)(snd_pcm_t*);
    int (*drop)(snd_pcm_t*);
    int (*start)(snd_pcm_t*);
    int (*state)(snd_pcm_t*);
    int (*delay)(snd_pcm_t*,snd_pcm_sframes_t*);
    snd_pcm_sframes_t (*write)(snd_pcm_t*,const void*,snd_pcm_uframes_t);
} api;
static int source_fd=-1;
static struct {
    SNDFILE *file;
    snd_pcm_t *pcm;
    SF_INFO info;
    int state, eof;
    uint64_t submitted, presented, last_progress_ns;
    size_t pos, count;
    int32_t samples[BLOCK*MAX_CH];
    char error[192];
} p;

static int error(const char *message) {
    snprintf(p.error,sizeof p.error,"%s",message);
    if (p.pcm) api.drop(p.pcm);
    p.state=FAILED;
    return -1;
}
void mp_close(void) {
    if (p.pcm) { api.drop(p.pcm); api.close(p.pcm); }
    if (p.file) api.sf_close(p.file);
    if (source_fd>=0) { close(source_fd); source_fd=-1; }
    memset(&p,0,sizeof p);
}
static int load_api(void) {
    if (api.sf && api.alsa) return 1;
    api.sf=dlopen("libsndfile.so.1",RTLD_NOW|RTLD_LOCAL);
    api.alsa=dlopen("libasound.so.2",RTLD_NOW|RTLD_LOCAL);
    if (!api.sf || !api.alsa) goto fail;
#define SYM(lib,member,name) do { void *address=dlsym(api.lib,name); if (!address) goto fail; memcpy(&api.member,&address,sizeof address); } while (0)
    SYM(sf,open_fd,"sf_open_fd"); SYM(sf,sf_close,"sf_close");
    SYM(sf,readf,"sf_readf_int"); SYM(sf,seek,"sf_seek");
    SYM(sf,sf_error,"sf_error");
    SYM(alsa,open,"snd_pcm_open"); SYM(alsa,close,"snd_pcm_close");
    SYM(alsa,format,"snd_pcm_format_value"); SYM(alsa,params,"snd_pcm_set_params");
    SYM(alsa,prepare,"snd_pcm_prepare"); SYM(alsa,drop,"snd_pcm_drop");
    SYM(alsa,start,"snd_pcm_start"); SYM(alsa,state,"snd_pcm_state");
    SYM(alsa,delay,"snd_pcm_delay"); SYM(alsa,write,"snd_pcm_writei");
#undef SYM
    return 1;
fail:
    if (api.sf) dlclose(api.sf);
    if (api.alsa) dlclose(api.alsa);
    memset(&api,0,sizeof api);
    return 0;
}
static int copy_arg(char *out,size_t cap,const uint8_t *in,size_t len) {
    if (!in || !len || len>=cap || memchr(in,0,len)) return 0;
    memcpy(out,in,len); out[len]=0; return 1;
}
static int open_source(int fd,const char *dev) {
    if (fd<0) return error("Cannot open local file");
    struct stat st;
    if (fstat(fd,&st)<0 || !S_ISREG(st.st_mode)) { close(fd); return error("Not a regular local file"); }
    p.file=api.open_fd(fd,SFM_READ,&p.info,0);
    if (!p.file) { close(fd); return error("Audio format unsupported or invalid"); }
    source_fd=fd;
    if (p.info.channels<1 || p.info.channels>MAX_CH || p.info.samplerate<8000 || p.info.samplerate>192000 ||
        p.info.frames<=0 || !p.info.seekable) return error("Only seekable mono/stereo 8-192 kHz files supported");
    if (api.open(&p.pcm,dev,PCM_PLAYBACK,PCM_NONBLOCK)<0) return error("Cannot open ALSA output");
    int format=api.format("S32_LE");
    if (format<0 || api.params(p.pcm,format,RW_INTERLEAVED,(unsigned)p.info.channels,(unsigned)p.info.samplerate,1,50000)<0)
        return error("Cannot configure ALSA PCM");
    p.state=READY;
    return 0;
}

/* Trusted CLI only. The browser bridge should use inherited descriptors instead. */
int mp_open(const uint8_t *path,size_t len,const uint8_t *device,size_t devlen) {
    char file[4096],dev[256];
    mp_close();
    if (!copy_arg(file,sizeof file,path,len) || !copy_arg(dev,sizeof dev,device,devlen)) return error("Invalid path/device");
    if (!load_api()) return error("libsndfile or ALSA runtime unavailable");
    return open_source(open(file,O_RDONLY|O_CLOEXEC|O_NONBLOCK),dev);
}
/* Adopt an inherited descriptor. Reopen through procfs to get an independent read offset.
   No caller-controlled pathname; reject non-regular and non-read-capable descriptors. */
int mp_open_inherited(uint32_t inherited,const uint8_t *device,size_t devlen) {
    char dev[256],path[64];
    struct stat st;
    mp_close();
    if (inherited<3 || inherited>0x7fffffffU || !copy_arg(dev,sizeof dev,device,devlen))
        return error("Invalid inherited descriptor/device");
    if (!load_api()) return error("libsndfile or ALSA runtime unavailable");
    int fd=(int)inherited;
    int flags=fcntl(fd,F_GETFL);
    if (flags<0 || (flags&O_PATH) || (flags&O_ACCMODE)==O_WRONLY || fstat(fd,&st)<0 || !S_ISREG(st.st_mode))
        return error("Inherited descriptor is not a readable regular file");
    snprintf(path,sizeof path,"/proc/self/fd/%d",fd);
    int independent=open(path,O_RDONLY|O_CLOEXEC|O_NONBLOCK);
    if (independent<0) return error("Cannot reopen inherited descriptor");
    /* Child owns this inherited copy; closure cannot affect parent's descriptor. */
    close(fd);
    return open_source(independent,dev);
}
uint32_t mp_output_bits(void) { return 32; }

static uint64_t monotonic_ns(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) return 0;
    return (uint64_t)t.tv_sec*1000000000u+(uint64_t)t.tv_nsec;
}
static void update_position(void) {
    snd_pcm_sframes_t delay=0;
    if (p.state!=PLAYING || api.delay(p.pcm,&delay)<0) return;
    uint64_t pending=delay>0?(uint64_t)delay:0;
    uint64_t heard=p.submitted>pending?p.submitted-pending:0;
    if (heard>p.presented) { p.presented=heard; p.last_progress_ns=monotonic_ns(); }
}
static int reposition(uint64_t frame) {
    if (!p.file || frame>(uint64_t)p.info.frames) return -1;
    if (api.drop(p.pcm)<0 || api.prepare(p.pcm)<0 ||
        api.seek(p.file,(int64_t)frame,SEEK_SET)!=(int64_t)frame) return error("Seek/reset failed");
    p.pos=p.count=0; p.eof=0; p.submitted=p.presented=frame;
    return 0;
}
int mp_play(void) {
    if (p.state==PLAYING) return 0;
    if (p.state!=READY && p.state!=PAUSED && p.state!=ENDED) return -1;
    if (p.state==ENDED && reposition(0)<0) return -1;
    p.last_progress_ns=monotonic_ns();
    p.state=PLAYING; return 0;
}
int mp_pause(void) {
    if (p.state!=PLAYING) return p.state==PAUSED?0:-1;
    update_position();
    /* Drop unpresented data and rewind decoder to estimated audible position. */
    if (reposition(p.presented)<0) return -1;
    p.state=PAUSED; return 0;
}
int mp_seek(uint64_t frame) {
    if (p.state==EMPTY || p.state==FAILED || !p.pcm) return -1;
    int was_playing=p.state==PLAYING;
    if (reposition(frame)<0) return -1;
    p.last_progress_ns=monotonic_ns();
    p.state=was_playing?PLAYING:PAUSED;
    return 0;
}
int mp_tick(void) {
    if (p.state!=PLAYING) return p.state==FAILED?-1:0;
    update_position();
    uint64_t now=monotonic_ns();
    if (now && p.last_progress_ns && now-p.last_progress_ns>10000000000ULL) return error("Audio device made no presentation progress for 10 seconds");
    if (p.pos==p.count && !p.eof) {
        int64_t n=api.readf(p.file,p.samples,BLOCK);
        if (n<0 || (n==0 && api.sf_error(p.file))) return error("Decode failed");
        p.pos=0; p.count=(size_t)n; p.eof=n==0;
    }
    if (p.pos<p.count) {
        snd_pcm_sframes_t n=api.write(p.pcm,p.samples+p.pos*(size_t)p.info.channels,p.count-p.pos);
        if (n==-EAGAIN || n==-EINTR) return 0;
        if (n==-EPIPE || n==-ESTRPIPE) {
            /* Rewind to last reported presentation, instead of silently losing pending audio. */
            if (reposition(p.presented)<0) return -1;
            return 0;
        }
        if (n<0 || (size_t)n>p.count-p.pos) return error("ALSA write failed");
        p.pos+=(size_t)n; p.submitted+=(uint64_t)n;
        update_position();
    } else if (p.eof) {
        if (p.submitted>p.presented && api.state(p.pcm)==PCM_PREPARED && api.start(p.pcm)<0)
            return error("ALSA start failed");
        update_position();
        if (p.presented>=p.submitted) {
            if (p.submitted!=(uint64_t)p.info.frames) return error("Incomplete stream");
            p.state=ENDED;
            api.drop(p.pcm);
        }
    }
    return 0;
}
uint32_t mp_state(void) { return (uint32_t)p.state; }
uint64_t mp_position(void) { update_position(); return p.presented; }
uint64_t mp_duration(void) { return (uint64_t)p.info.frames; }
uint32_t mp_rate(void) { return (uint32_t)p.info.samplerate; }
uint32_t mp_channels(void) { return (uint32_t)p.info.channels; }
uint32_t mp_drm(void) { return 0; }
void mp_sleep(void) { struct timespec t={0,5000000}; nanosleep(&t,NULL); }
uint32_t mp_error_text(uint8_t *out,size_t cap) {
    size_t n=strlen(p.error); if (n>cap) n=cap;
    if (out && n) memcpy(out,p.error,n);
    return (uint32_t)n;
}

/* Bounded command pipe; sleep indefinitely while paused/ready. No file paths in commands. */
#include <poll.h>
int32_t mp_command(uint8_t *out,size_t cap,int32_t timeout_ms) {
    static uint8_t line[256];
    static size_t used;
    static int overflow;
    if (!out || cap<sizeof line) return -3;
    for (size_t i=0;i<256;i++) {
        struct pollfd fd={STDIN_FILENO,POLLIN,0};
        int ready=poll(&fd,1,i?0:timeout_ms);
        if (ready<0) return errno==EINTR?0:-2;
        if (!ready) return 0;
        uint8_t ch;
        ssize_t n=read(STDIN_FILENO,&ch,1);
        if (n<=0) return n<0 && errno==EINTR?0:-2;
        if (ch=='\n') {
            int32_t result=overflow?-3:(int32_t)used;
            if (!overflow && used) memcpy(out,line,used);
            used=0; overflow=0;
            return result;
        }
        if (used<sizeof line) line[used++]=ch;
        else overflow=1;
    }
    return 0;
}
