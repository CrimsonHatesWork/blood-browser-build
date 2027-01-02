"""Local, clear fragmented MP4 HLS transport regression. No network or keys."""
import pathlib,subprocess,tempfile
with tempfile.TemporaryDirectory(prefix='r35-hls-') as d:
    root=pathlib.Path(d)
    subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-f','lavfi','-i','anullsrc=r=48000:cl=mono','-t','6','-c:a','aac','-f','hls','-hls_time','1','-hls_playlist_type','vod','-hls_segment_type','fmp4','-hls_segment_filename',str(root/'part-%03d.m4s'),str(root/'local.m3u8')],check=True)
    playlist=(root/'local.m3u8').read_text()
    assert '#EXT-X-KEY' not in playlist and '://' not in playlist and '#EXT-X-ENDLIST' in playlist
    assert len(list(root.glob('*.m4s')))>=5
    p=subprocess.Popen(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','file,pipe','-i',str(root/'local.m3u8'),'-f','s16le','-ac','1','-ar','48000','pipe:1'],stdout=subprocess.PIPE)
    total=0
    while chunk:=p.stdout.read(8192):
        total+=len(chunk)
        assert total<650000
    assert p.wait(timeout=10)==0 and 560000<=total<=600000,total
    print('PASS clear local fMP4 HLS segmented decode: %d PCM bytes, 8 KiB reader' % total)
