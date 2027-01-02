//! Local, pre-authorized synthetic fixtures only. No Apple catalog identifiers.
pub const FIXTURES: [&str;3]=["fixture-a","fixture-b","fixture-c"];
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub enum Repeat { None,One,All }
impl Repeat{
    pub fn text(self)->&'static str{match self{Self::None=>"none",Self::One=>"one",Self::All=>"all"}}
}
#[derive(Debug)]
pub struct Queue{pub ids:Vec<String>,pub index:Option<usize>,pub repeat:Repeat,pub autoplay:bool,pub shuffle:bool}
impl Queue{
    pub fn new()->Self{Self{ids:vec![FIXTURES[0].into(),FIXTURES[1].into()],index:Some(0),repeat:Repeat::None,autoplay:false,shuffle:false}}
    pub fn valid(ids:&[String])->bool{ids.len()<=128&&ids.iter().all(|id|FIXTURES.contains(&id.as_str()))}
    pub fn current(&self)->Option<&str>{self.index.and_then(|i|self.ids.get(i)).map(String::as_str)}
    pub fn replace(&mut self,ids:Vec<String>,index:usize)->bool{
        if !Self::valid(&ids)||index>=ids.len(){return false}
        self.ids=ids;self.index=Some(index);true
    }
    pub fn enqueue(&mut self,ids:Vec<String>,next:bool)->bool{
        if !Self::valid(&ids)||ids.is_empty()||self.ids.len()+ids.len()>128{return false}
        let at=if next{self.index.map_or(0,|i|i+1)}else{self.ids.len()};
        self.ids.splice(at..at,ids);if self.index.is_none(){self.index=Some(0)}true
    }
    pub fn move_item(&mut self,from:usize,to:usize)->bool{
        if from>=self.ids.len()||to>=self.ids.len(){return false}
        let id=self.ids.remove(from);self.ids.insert(to,id);
        self.index=self.index.map(|i|if i==from{to}else if from<i&&i<=to{i-1}else if to<=i&&i<from{i+1}else{i});true
    }
    /// True in second tuple position means the current occurrence changed.
    pub fn remove(&mut self,at:usize)->(bool,bool){
        if at>=self.ids.len(){return(false,false)}
        let old=self.index;self.ids.remove(at);
        self.index=old.and_then(|i|if self.ids.is_empty(){None}else if i==at{Some(i.min(self.ids.len()-1))}else if i>at{Some(i-1)}else{Some(i)});
        (true,old==Some(at))
    }
    pub fn next(&mut self,natural:bool)->bool{
        let Some(i)=self.index else{return false};
        if natural&&self.repeat==Repeat::One{return true}
        if i+1<self.ids.len(){self.index=Some(i+1);return true}
        if self.repeat==Repeat::All{self.index=Some(0);return true}
        if natural&&self.autoplay&&self.ids.len()<128{
            if let Some(id)=FIXTURES.iter().find(|id|!self.ids.iter().any(|s|s==**id)){
                self.ids.push((*id).into());self.index=Some(self.ids.len()-1);return true
            }
        }
        false
    }
    pub fn previous(&mut self)->bool{
        let Some(i)=self.index else{return false};
        if i>0{self.index=Some(i-1);true}else if self.repeat==Repeat::All&&!self.ids.is_empty(){self.index=Some(self.ids.len()-1);true}else{false}
    }
}
#[cfg(test)]
mod tests{
 use super::*;
 #[test]fn repeat_one_never_advances(){let mut q=Queue::new();q.repeat=Repeat::One;assert!(q.next(true));assert_eq!(q.index,Some(0));assert!(q.next(false));assert_eq!(q.index,Some(1));}
 #[test]fn repeat_all_and_autoplay(){let mut q=Queue::new();q.autoplay=true;assert!(q.next(true));assert!(q.next(true));assert_eq!(q.current(),Some("fixture-c"));assert!(!q.next(true));q.repeat=Repeat::All;assert!(q.next(true));assert_eq!(q.index,Some(0));}
 #[test]fn duplicates_preserve_occurrence(){let mut q=Queue::new();assert!(q.enqueue(vec!["fixture-a".into()],true));q.index=Some(1);assert!(q.move_item(0,2));assert_eq!(q.index,Some(0));assert_eq!(q.remove(2),(true,false));assert_eq!(q.index,Some(0));assert_eq!(q.remove(0),(true,true));assert_eq!(q.current(),Some("fixture-b"));}
 #[test]fn rejects_catalog_and_bad_index(){let mut q=Queue::new();assert!(!q.replace(vec!["123".into()],0));assert!(!q.replace(vec!["fixture-a".into()],1));assert_eq!(q.current(),Some("fixture-a"));}
}
