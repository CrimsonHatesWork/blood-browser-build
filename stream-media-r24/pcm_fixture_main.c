// SPDX-License-Identifier: GPL-3.0-or-later
// Local reference adapter for streaming decoding when libav headers are absent.
#include "pcm_sink.h"
#include <stdio.h>
#include <errno.h>
#include <unistd.h>
#include <stdint.h>
int main(void) {
    Sink s; if(sink_open(&s)<0)return 1;
    int result=1; uint8_t data[2048]; size_t used=0;
    for (;;) {
        ssize_t n=read(STDIN_FILENO,data+used,sizeof(data)-used);
        if(n<0) {if(errno==EINTR)continue;goto done;}
        if(!n)break;
        used+=(size_t)n;
        // process every available complete sample without waiting for a full block
        size_t complete=used/2;int16_t pcm[1024];
        for(size_t i=0;i<complete;i++)pcm[i]=(int16_t)((uint16_t)data[2*i]|(uint16_t)data[2*i+1]<<8);
        if(complete && sink_submit(&s,pcm,complete)<0)goto done;
        if(used%2)data[0]=data[used-1];
        used%=2;
    }
    if(!used&&sink_finish(&s)==0)result=0;
done:
    sink_close(&s);return result;
}
