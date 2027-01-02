// Local generated silence test sink, not a production decoder or CDM.
#include "../native-playback-r29/fixture-player.hh"
#include <iostream>
#include <vector>
int main(){
    FixturePlayer p;
    if(!p.open())return 1;
    char op;
    while(std::cin>>op){
        bool ok=false;
        if(op=='A'){
            size_t n=0;if(!(std::cin>>n)||n==0||n>120000||n%2||std::cin.get()!='\n')return 2;
            std::vector<uint8_t> b(n);if(!std::cin.read(reinterpret_cast<char*>(b.data()),n))return 2;
            ok=p.append(b.data(),n);
        }else if(op=='P')ok=p.play();
        else if(op=='H')ok=p.pause();
        else if(op=='S'){uint32_t at=0;if(!(std::cin>>at))return 2;ok=p.seek(at);}
        else if(op=='E'){uint32_t n=0;if(!(std::cin>>n))return 2;ok=p.end(n);}
        else if(op=='Q')ok=true;
        else if(op=='X')return 0;
        else return 2;
        auto s=p.snapshot();
        std::cout<<ok<<' '<<unsigned(s.state)<<' '<<s.buffered<<' '<<s.position<<' '<<s.submitted<<'\n'<<std::flush;
    }
    return 0;
}
