// Offline, stereo-linked 48 kHz speech restoration. The only I/O is local float PCM.
// 1024-point sine windows, 75% overlap, centered padding. No added sample delay.
#include <array>
#include <complex>
#include <cmath>
#include <vector>
#include <algorithm>
#include <iostream>
#include <fstream>
#include <iomanip>
#include <cstring>
#include <cstdlib>
using namespace std;
constexpr int N=1024,H=N/4,K=N/2+1;
constexpr float PI=3.14159265358979323846f;
using C=complex<float>;
using Band=array<float,K>;
using Frame=array<C,N>;
array<float,N> win;
Frame roots;
float unit(float x){return clamp(x,0.f,1.f);}
float db(float p){return 10.f*log10f(max(1e-12f,p));}
float amp(float l){return powf(10.f,l*.05f);}
void fft(Frame& a,bool inv){
    for(int i=1,j=0;i<N;i++){
        int b=N>>1;
        while(j&b){j^=b;b>>=1;}
        j^=b;if(i<j)swap(a[i],a[j]);
    }
    for(int d=1;d<N;d*=2)for(int i=0;i<N;i+=2*d)for(int j=0;j<d;j++){
        auto w=roots[j*N/(2*d)];
        C t=a[i+j+d]*(inv?conj(w):w);
        a[i+j+d]=a[i+j]-t;a[i+j]+=t;
    }
}
struct Stereo{float c[2];};
struct Level{float rms,high,low;};
struct Params{float noise,room,sibilance,bass,breath,level,presence,repair;};
using Block=array<Stereo,N>;
long long clipped=0,pops=0,patch=0;
void repair(Block &buf,float mix,bool last){
    // Only short flat-tops and isolated outliers. Never replace a sustained vowel.
    for(int ch=0;ch<2;ch++){
        auto at=[&](int i)->float&{return buf[i].c[ch];};
        for(int i=H;i<2*H;i++){
            float v=at(i);
            if(!isfinite(v))throw runtime_error("invalid PCM");
            if(abs(v)>=.998f)clipped++;
            if(!mix)continue;
            if(abs(v)>=.998f&&abs(at(i-1))<.998f){
                int b=i+1;while(b<i+49&&abs(at(b))>=.998f&&at(b)*v>0)b++;
                if(b>i+1&&b<i+49){
                    float rise=min(.14f,min(abs(v-at(i-1)),abs(v-at(b)))*(b-i)*.23f);
                    for(int k=i;k<b;k++)at(k)+=copysignf(mix*rise*sinf(PI*(k-i+.5f)/(b-i)),v);
                    patch++;
                }
            }else if(abs(v-(at(i-1)+at(i+1))*.5f)>.24f&&abs(at(i-1)-at(i+1))<.06f&&
                     abs(at(i-2)-at(i-1))+abs(at(i+1)-at(i+2))<.085f){
                at(i)+=mix*((at(i-1)+at(i+1))*.5f-v);pops++;
            }
        }
    }
}
float percentile(vector<float> x,float p){
    size_t j=size_t((x.size()-1)*p);nth_element(x.begin(),x.begin()+j,x.end());return x[j];
}
int main(int argc,char**argv)try{
    if(argc!=9)return 2;
    float val[8];for(int i=0;i<8;i++){val[i]=stof(argv[i+1]);if(!(val[i]>=0&&val[i]<=1))return 2;}
    Params q{val[0],val[1],val[2],val[3],val[4],val[5],val[6],val[7]};
    for(int i=0;i<N;i++){win[i]=sin(PI*(i+.5f)/N);roots[i]=polar(1.f,-2*PI*i/N);}
    ifstream file("in.f32",ios::binary|ios::ate);
    auto bytes=(long long)file.tellg();if(bytes<=0||bytes%8||bytes>5600000000LL)return 3;
    long long samples=bytes/8;
    ofstream out("out.f32",ios::binary);
    // Histogram per bin estimates the local stationary floor without assuming
    // that the opening of a take is silence.
    static int hist[K][121];
    vector<Level> levels;
    Band floorP{},late{},mask{};mask.fill(1);
    float ref=0,floorDb=0,lev=0,noiseDb=0,essDb=0,tailDb=0,breathDb=0,popDb=0;
    long long written=0;
    for(int pass=0;pass<2;pass++){
        file.clear();file.seekg(0);
        Block src{},acc{};
        // Keep an extra 2 hops of lookahead for boundary-safe sample repair.
        Block look{};
        auto read=[&](){
            memmove(look.data(),look.data()+H,(N-H)*8);
            fill(look.end()-H,look.end(),Stereo{});
            file.read((char*)&look[N-H],H*8);
        };
        read();read();
        int ix=0;
        for(long long pos=H-N;pos<samples;pos+=H,ix++){
            read();if(pass)repair(look,q.repair,false);
            memmove(src.data(),src.data()+H,(N-H)*8);
            copy(look.begin()+H,look.begin()+2*H,src.end()-H);
            Frame l,r;
            float power=0;
            for(int i=0;i<N;i++){
                l[i]=src[i].c[0]*win[i];r[i]=src[i].c[1]*win[i];power+=norm(l[i])+norm(r[i]);
            }
            fft(l,false);fft(r,false);
            Band mag{};float hi=0,lo=0,mid=0;
            for(int k=0;k<K;k++){
                float hz=k*(48000.f/N);
                float x=mag[k]=(norm(l[k])+norm(r[k]))*(2.f/(N*N));
                if(hz<155)lo+=x;else if(hz<4550)mid+=x;else if(hz<11500)hi+=x;
                if(!pass)hist[k][clamp(int(-db(x)+.5f),0,120)]++;
            }
            if(!pass){levels.push_back({db(power/N),hi/(hi+mid+1e-12f),lo/(lo+mid+1e-12f)});continue;}
            const Level a=levels[ix];
            float nearPower=0;int cnt=0;
            for(int j=max(0,ix-38);j<min(int(levels.size()),ix+34);j++){
                if(levels[j].rms>max(ref-23,floorDb+3)){nearPower+=powf(10,levels[j].rms*.1f);cnt++;}
            }
            // Slow gain ride only in active speech. Avoid raising room tone.
            float local=cnt?db(nearPower/cnt):ref;
            float ride=clamp(-20-ref,-9.f,9.f)+clamp((ref-local)*.68f,-6.f,6.f);
            if(ref<-53||cnt==0)ride=min(0.f,ride);
            ride*=q.level;
            lev=ix?lev+(ride-lev)*(ride<lev?.065f:.021f):ride;
            float quiet=unit((ref-14-a.rms)/13)*unit((ref-floorDb-6)/12);
            float airy=unit((a.high-.08f)*4)*unit((ref-8-a.rms)/12);
            float gap=q.breath*max(5.f*quiet,8.f*airy);
            float ess=q.sibilance*10*unit((a.high-.18f)*2.6f)*unit((a.rms-ref+26)/16);
            float plosive=q.bass*14*unit((a.low-.50f)*2.8f);
            essDb=max(essDb,ess);breathDb=max(breathDb,gap);popDb=max(popDb,plosive);
            Band gain{};
            for(int k=0;k<K;k++){
                float hz=k*(48000.f/N);
                float p=mag[k];
                float floorRatio=floorP[k]/(p+1e-14f);
                float den=q.noise*min(18.f,10*log10f(1+13*floorRatio));
                // A delayed exponential envelope estimates the late field on falling edges.
                float tail=q.room*min(10.f,5*log10f(1+max(0.f,late[k]/(p+1e-13f)-1.f)));
                late[k]=.967f*late[k]+.033f*p;
                if(p>1e-9f){tailDb=max(tailDb,tail);noiseDb=max(noiseDb,den);}
                float hp=q.bass*min(35.f,10*log10f(1+powf(78.f/max(hz,1.f),6)));
                float eq=q.presence*(2.4f*expf(-powf((hz-3100)/1550,2))-1.8f*expf(-powf((hz-310)/168,2)));
                float cut=hp+plosive*unit((240-hz)/118)+ess*unit((hz-3700)/1700)*unit((13500-hz)/2700);
                gain[k]=amp(eq-cut-min(22.f,den+tail+gap)+lev);
            }
            for(int k=0;k<K;k++){
                float g=k>3&&k<K-1?.25f*(gain[k-1]+2*gain[k]+gain[k+1]):gain[k];
                mask[k]=ix?mask[k]+(g-mask[k])*(g<mask[k]?.50f:.32f):g;
                l[k]*=mask[k];r[k]*=mask[k];if(k&&k<K-1){l[N-k]=conj(l[k]);r[N-k]=conj(r[k]);}
            }
            fft(l,true);fft(r,true);
            for(int i=0;i<N;i++){
                acc[i].c[0]+=l[i].real()*win[i]/(2*N);
                acc[i].c[1]+=r[i].real()*win[i]/(2*N);
            }
            if(pos>=0){auto n=min<long long>(H,samples-pos);out.write((const char*)acc.data(),n*8);written+=n;}
            memmove(acc.data(),acc.data()+H,(N-H)*8);fill(acc.end()-H,acc.end(),Stereo{});
        }
        if(!pass){
            vector<float> rms;for(auto a:levels)if(a.rms>-95)rms.push_back(a.rms);
            if(rms.empty())rms.push_back(-120);
            ref=percentile(rms,.87f);floorDb=percentile(rms,.1f);
            for(int k=0;k<K;k++){
                int n=0;for(int d=120;d>=0;d--){
                    n+=hist[k][d];if(n>=max(1,ix/8)){floorP[k]=powf(10.f,-.1f*d);break;}
                }
            }
        }
    }
    out.close();if(!out||written!=samples)return 4;
    cout<<fixed<<setprecision(2)<<"{\"active_db\":"<<ref<<",\"quiet_db\":"<<floorDb
        <<",\"clipped_samples\":"<<clipped<<",\"flat_tops\":"<<patch<<",\"clicks\":"<<pops
        <<",\"max_reduction_db\":{\"noise\":"<<noiseDb<<",\"room\":"<<tailDb<<",\"plosive\":"<<popDb
        <<",\"sibilance\":"<<essDb<<",\"quiet_breath\":"<<breathDb<<"}}\n";
    return 0;
}catch(...){return 5;}
