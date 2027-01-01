"""Trusted test-only synthetic AAC fixtures. No network or protected content."""
import io, struct, subprocess, wave

def make_fixture():
    return subprocess.check_output([
        'ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i',
        'anullsrc=r=48000:cl=mono','-t','4','-c:a','aac','-movflags',
        '+empty_moov+default_base_moof+frag_keyframe','-frag_duration','1000000',
        '-f','mp4','pipe:1'],timeout=20)

def verify_boxes(data):
    pos=0; kinds=[]
    while pos<len(data):
        assert len(data)-pos>=8
        size,kind=struct.unpack_from('>I4s',data,pos)
        assert 8<=size<=len(data)-pos
        kinds.append(kind); pos+=size
    assert kinds[:2]==[b'ftyp',b'moov']
    rest=kinds[2:]
    if rest[-1]==b'mfra': rest=rest[:-1]
    assert len(rest)>=4 and len(rest)%2==0
    assert rest==[b'moof',b'mdat']*(len(rest)//2)
    return len(rest)//2

def decode(data,fixture,decoder=None):
    # This test transport is deliberately not a generic media decoder API.
    assert data==fixture and len(data)<=8*1024*1024
    verify_boxes(data)
    if decoder:
        wav=subprocess.check_output([decoder,'--wav-fixture'],input=data,timeout=20)
    else:
        pcm=subprocess.check_output(['ffmpeg','-hide_banner','-loglevel','error',
            '-protocol_whitelist','pipe','-f','mov','-i','pipe:0','-f','s16le',
            '-acodec','pcm_s16le','pipe:1'],input=data,timeout=20)
        output=io.BytesIO()
        with wave.open(output,'wb') as w:
            w.setparams((1,2,48000,0,'NONE','not compressed')); w.writeframes(pcm)
        wav=output.getvalue()
    with wave.open(io.BytesIO(wav),'rb') as w:
        assert (w.getnchannels(),w.getsampwidth(),w.getframerate())==(1,2,48000)
        assert 192000<=w.getnframes()<=194048
        assert not any(w.readframes(w.getnframes()))
    return wav

if __name__=='__main__':
    import os
    f=make_fixture(); w=decode(f,f,os.environ.get('AAC_DECODER'))
    print(f'PASS {len(f)} bytes, {verify_boxes(f)} fragments, {len(w)-44} PCM bytes')
