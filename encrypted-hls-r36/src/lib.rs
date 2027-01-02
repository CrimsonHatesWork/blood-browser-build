//! Bounded fMP4 HLS VOD schedule. Never opens a network connection, obtains
//! licenses, decodes keys, or advertises a DRM provider.
//! An authorized, licensed playback backend must consume this schedule.
use std::collections::BTreeMap;
const MAX_MANIFEST:usize=512*1024;
const MAX_SEGMENTS:usize=4096;
const WIDEVINE:&str="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed";
#[derive(Clone,Debug,PartialEq,Eq)]
pub enum Scheme{Cenc,Cbcs}
#[derive(Clone,Debug,PartialEq,Eq)]
pub struct Protection{pub scheme:Scheme,pub key_format:String,pub descriptor:String}
#[derive(Clone,Debug,PartialEq,Eq)]
pub struct Range{pub offset:u64,pub length:u64}
#[derive(Clone,Debug,PartialEq,Eq)]
pub struct Init{pub uri:String,pub range:Option<Range>,pub protection:Option<Protection>}
#[derive(Clone,Debug,PartialEq,Eq)]
pub struct Segment{pub sequence:u64,pub duration_ms:u64,pub uri:String,pub range:Option<Range>,pub init:Init,pub protection:Option<Protection>,pub discontinuity:bool}
#[derive(Clone,Debug,PartialEq,Eq)]
pub enum Error{Limit,Malformed,Unsupported,Incomplete}
type Result<T>=std::result::Result<T,Error>;
fn attrs(input:&str)->Result<BTreeMap<&str,&str>>{
 let mut out=BTreeMap::new();let mut rest=input;
 while !rest.is_empty(){
  let (name,value)=rest.split_once('=').ok_or(Error::Malformed)?;
  if name.is_empty()||!name.bytes().all(|x|x.is_ascii_uppercase()||x.is_ascii_digit()||x==b'-'){return Err(Error::Malformed)}
  let (v,next)=if let Some(q)=value.strip_prefix('"'){
   let (v,tail)=q.split_once('"').ok_or(Error::Malformed)?;
   if tail.is_empty(){(v,"")}else{(v,tail.strip_prefix(',').ok_or(Error::Malformed)?)}
  }else{value.split_once(',').unwrap_or((value,""))};
  if v.is_empty()||out.insert(name,v).is_some(){return Err(Error::Malformed)}rest=next;
 }
 Ok(out)
}
fn uri(s:&str)->Result<String>{
 // Preserve reference verbatim. A caller must resolve against its trusted
 // manifest URL and apply its own origin/redirect policy before retrieval.
 if s.is_empty()||s.len()>8192||s.chars().any(|c|c.is_control()||c.is_whitespace()) {return Err(Error::Malformed)}
 Ok(s.to_owned())
}
fn duration(s:&str)->Result<u64>{
 let x=s.split(',').next().ok_or(Error::Malformed)?.parse::<f64>().map_err(|_|Error::Malformed)?;
 if !x.is_finite()||x<=0.0||x>3600.0{return Err(Error::Malformed)}
 Ok((x*1000.0).round() as u64)
}
fn range(s:&str,prev:Option<u64>)->Result<Range>{
 let(l,o)=s.split_once('@').map_or((s,None),|(l,o)|(l,Some(o)));
 let length=l.parse::<u64>().map_err(|_|Error::Malformed)?;
 let offset=match o{Some(o)=>o.parse::<u64>().map_err(|_|Error::Malformed)?,None=>prev.ok_or(Error::Malformed)?};
 if length==0||length>64*1024*1024||offset.checked_add(length).is_none(){return Err(Error::Limit)}
 Ok(Range{offset,length})
}
pub fn parse(text:&str)->Result<Vec<Segment>>{
 if text.len()>MAX_MANIFEST{return Err(Error::Limit)}
 let mut lines=text.lines();
 if lines.next().map(str::trim_end)!=Some("#EXTM3U"){return Err(Error::Malformed)}
 let mut seq=0u64;let mut seq_seen=false;let mut key=None;let mut init=None;
 let mut pending_duration=None;let mut pending_range=None;let mut dis=false;let mut ended=false;let mut out:Vec<Segment>=vec![];
 for raw in lines{
  let line=raw.trim_end_matches('\r');
  if line.is_empty(){continue}
  if line.len()>16384{return Err(Error::Limit)}
  if ended{return Err(Error::Malformed)}
  if let Some(v)=line.strip_prefix("#EXT-X-MEDIA-SEQUENCE:"){
   if seq_seen||!out.is_empty(){return Err(Error::Malformed)}
   seq=v.parse().map_err(|_|Error::Malformed)?;seq_seen=true;
  }else if let Some(v)=line.strip_prefix("#EXT-X-KEY:"){
   let a=attrs(v)?;let method=*a.get("METHOD").ok_or(Error::Malformed)?;
   if method=="NONE"{if a.len()!=1{return Err(Error::Malformed)}key=None;}
   else{
    let scheme=match method{"SAMPLE-AES-CTR"=>Scheme::Cenc,"SAMPLE-AES"=>Scheme::Cbcs,_=>return Err(Error::Unsupported)};
    let format=*a.get("KEYFORMAT").ok_or(Error::Unsupported)?;
    if format!=WIDEVINE{return Err(Error::Unsupported)}
    if a.get("KEYFORMATVERSIONS").is_some_and(|x|*x!="1"){return Err(Error::Unsupported)}
    if a.contains_key("IV"){return Err(Error::Unsupported)}
    let descriptor=uri(a.get("URI").ok_or(Error::Malformed)?)?;
    key=Some(Protection{scheme,key_format:format.to_owned(),descriptor});
   }
  }else if let Some(v)=line.strip_prefix("#EXT-X-MAP:"){
   let a=attrs(v)?;
   let r=a.get("BYTERANGE").map(|v|range(v,None)).transpose()?;
   init=Some(Init{uri:uri(a.get("URI").ok_or(Error::Malformed)?)?,range:r,protection:key.clone()});
  }else if let Some(v)=line.strip_prefix("#EXTINF:"){
   if pending_duration.is_some(){return Err(Error::Malformed)}
   pending_duration=Some(duration(v)?);
  }else if let Some(v)=line.strip_prefix("#EXT-X-BYTERANGE:"){
   if pending_range.is_some(){return Err(Error::Malformed)}
   pending_range=Some(v);
  }else if line=="#EXT-X-DISCONTINUITY"{dis=true}
  else if line=="#EXT-X-ENDLIST"{ended=true}
  else if line.starts_with('#'){
   // Do not silently accept master playlists, partial segments, gaps, or
   // unrecognized EXT-X semantics. Ordinary comments are harmless.
   if line.starts_with("#EXT-X-")&&!["#EXT-X-VERSION:","#EXT-X-TARGETDURATION:","#EXT-X-PLAYLIST-TYPE:VOD","#EXT-X-INDEPENDENT-SEGMENTS","#EXT-X-DISCONTINUITY-SEQUENCE:","#EXT-X-PROGRAM-DATE-TIME:"].iter().any(|s|line.starts_with(s)){return Err(Error::Unsupported)}
  }else{
   if out.len()>=MAX_SEGMENTS{return Err(Error::Limit)}
   let uri=uri(line)?;
   let prev=out.last().filter(|s|s.uri==uri).and_then(|s|s.range.as_ref()).and_then(|r|r.offset.checked_add(r.length));
   let range=pending_range.take().map(|r|range(r,prev)).transpose()?;
   out.push(Segment{sequence:seq,duration_ms:pending_duration.take().ok_or(Error::Malformed)?,uri,range,init:init.clone().ok_or(Error::Unsupported)?,protection:key.clone(),discontinuity:dis});
   seq=seq.checked_add(1).ok_or(Error::Limit)?;dis=false;
  }
 }
 if !ended||out.is_empty()||pending_duration.is_some()||pending_range.is_some(){return Err(Error::Incomplete)}
 Ok(out)
}
/// No encrypted segment is submitted until a real authorized provider confirms
/// support for its scheme and its opaque protection descriptor.
pub trait LicensedProvider {
 fn supports(&self,scheme:&Scheme)->bool;
 fn ready_for(&self,protection:&Protection)->bool;
}
pub fn may_submit(s:&Segment,provider:&impl LicensedProvider)->bool{
 [&s.init.protection,&s.protection].into_iter().all(|p|p.as_ref().is_none_or(|k|provider.supports(&k.scheme)&&provider.ready_for(k)))
}
#[cfg(test)] mod tests{
 use super::*;
 fn key(method:&str,id:&str)->String{format!("#EXT-X-KEY:METHOD={method},KEYFORMAT=\"{WIDEVINE}\",URI=\"data:application/octet-stream;base64,{id}\"\n")}
 #[test]fn rotation_ranges(){
  let p=format!("#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:17\n{}#EXT-X-MAP:URI=\"init.mp4\",BYTERANGE=\"100@0\"\n#EXTINF:1.5,\n#EXT-X-BYTERANGE:20@100\nmedia.mp4\n{}#EXTINF:2,\n#EXT-X-BYTERANGE:30\nmedia.mp4\n#EXT-X-KEY:METHOD=NONE\n#EXT-X-DISCONTINUITY\n#EXT-X-MAP:URI=\"clear.mp4\"\n#EXTINF:2,\nclear.m4s\n#EXT-X-ENDLIST\n",key("SAMPLE-AES-CTR","aaa"),key("SAMPLE-AES","bbb"));
  let s=parse(&p).unwrap();assert_eq!(s.len(),3);assert_eq!(s[0].sequence,17);assert_eq!(s[0].duration_ms,1500);
  assert_eq!(s[1].range,Some(Range{offset:120,length:30}));assert_eq!(s[0].protection.as_ref().unwrap().scheme,Scheme::Cenc);assert_eq!(s[1].protection.as_ref().unwrap().scheme,Scheme::Cbcs);assert!(s[2].protection.is_none()&&s[2].discontinuity);
  struct P;impl LicensedProvider for P{fn supports(&self,_:&Scheme)->bool{false}fn ready_for(&self,_:&Protection)->bool{false}}
  assert!(!may_submit(&s[0],&P));assert!(!may_submit(&s[1],&P));assert!(may_submit(&s[2],&P));
 }
 #[test]fn rejects_unknown_and_live(){assert_eq!(parse("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\na\n"),Err(Error::Unsupported));assert_eq!(parse("#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"k\"\n"),Err(Error::Unsupported));assert_eq!(parse("#EXTM3U\n#EXT-X-MAP:URI=\"i\"\n#EXTINF:2,\na\n"),Err(Error::Incomplete));}
 #[test]fn rejects_bad_range(){assert_eq!(parse("#EXTM3U\n#EXT-X-MAP:URI=\"i\"\n#EXTINF:2,\n#EXT-X-BYTERANGE:10\na\n#EXT-X-ENDLIST\n"),Err(Error::Malformed));}
}
