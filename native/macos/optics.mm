// FRAME Live 3.0. macOS RGB compositor and offline cursor matcher.
#include <algorithm>
#include <cmath>
#include <vector>
#include <cstdint>
#include <cwchar>
#include <string>
#include <mutex>
#include <cstring>
#include <dispatch/dispatch.h>
#include <CoreText/CoreText.h>
#include <CoreGraphics/CoreGraphics.h>
#include <dlfcn.h>
#include <dirent.h>
#include <cstdlib>
#include <cctype>
using namespace std;
using U=unsigned char;
#define API extern "C" __attribute__((visibility("default")))
inline double sat(double x){return min(1.,max(0.,x));}
inline double sq(double x){return x*x;}
inline double dist(double x,double y,double w,double h,double r){
 double a=abs(x)-w+r,b=abs(y)-h+r;
 return (a>0&&b>0?sqrt(a*a+b*b):max(a,b))-r;
}

inline void tint(U *d,const double *rgb,double a){
 for(int c=0;c<3;c++) d[c]=int(.5+d[c]+(rgb[c]-d[c])*a);
}

// Zero-allocation Win32 OS thread-pool row striping + high-precision Gaussian LUT for 1080p/4K compositing.
namespace {
 double g_gauss[2050];
 std::once_flag g_lut_once;
 void init_gauss_lut(){
  for(int i=0;i<=2049;i++){
   double x=i*(4.25/2048.);
   g_gauss[i]=exp(-.5*x*x);
  }
 }
 inline double fast_gauss(double x){
  if(x>=4.25)return 0.;
  double pos=x*(2048./4.25);
  int idx=int(pos);
  double f=pos-idx;
  return g_gauss[idx]+(g_gauss[idx+1]-g_gauss[idx])*f;
 }

 template<typename F>
 inline void parallel_rows(int y0,int y1,int min_rows,F &&body){
  int total=y1-y0;
  if(total<min_rows){body(y0,y1);return;}
  constexpr int N=4;
  int step=(total+N-1)/N;
  dispatch_apply(N, dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^(size_t i){
   int a=y0+int(i)*step, b=min(y1, a+step);
   if(a<b) body(a,b);
  });
 }
}
// Pre-filter the moving plate at low resolution. Two separable box passes approximate
// a Gaussian. The full-size destination is never used as an in-place blur source.
struct Blur {
 int w,h; vector<U> data;
 Blur(const U*src,int sw,int sh,int W,int H,double radius,bool fill,double zoom=1.,double fx=.5,double fy=.5){
  int step=max(2,int(radius*.46));
  w=max(4,W/step);h=max(4,H/step);data.resize(w*h*3);
  double sc=fill?min(double(sw)/w,double(sh)/h)/(1.035*zoom):0;
  double dx=fill?sc:double(sw)/w,dy=fill?sc:double(sh)/h;
  double ox=clamp(fx*sw-dx*w*.5,0.,max(0.,sw-dx*w));
  double oy=clamp(fy*sh-dy*h*.5,0.,max(0.,sh-dy*h));
  int samples=fill?clamp(int(ceil(dx/2)),2,10):2;
  for(int y=0;y<h;y++)for(int x=0;x<w;x++){
   int sum[3]={};
   for(int j=0;j<samples;j++)for(int i=0;i<samples;i++){
    int a=clamp(int(ox+(x+(i+.5)/samples)*dx),0,sw-1);
    int b=clamp(int(oy+(y+(j+.5)/samples)*dy),0,sh-1);
    for(int c=0;c<3;c++)sum[c]+=src[3*(b*sw+a)+c];
   }
   for(int c=0;c<3;c++)data[(y*w+x)*3+c]=sum[c]/(samples*samples);
  }
  vector<U> tmp(data.size());
  int r=max(1,min(10,int(radius/step*1.1)));
  for(int pass=0;pass<4;pass++){
   int n=pass%2?h:w,m=pass%2?w:h,b=pass%2?w:1;
   for(int j=0;j<m;j++)for(int c=0;c<3;c++){
    int k=(pass%2?j:j*w)*3+c,sum=0;
    auto at=[&](int i){return data[k+3*b*clamp(i,0,n-1)];};
    for(int i=-r;i<=r;i++)sum+=at(i);
    for(int i=0;i<n;i++){tmp[k+i*b*3]=sum/(2*r+1);sum+=at(i+r+1)-at(i-r);}
   }
   data.swap(tmp);
  }
 }
 inline void get(double u,double v,double *rgb){
  double x=clamp(u*w-.5,0.,w-1.000001),y=clamp(v*h-.5,0.,h-1.000001);
  auto p=&data[(int(y)*w+int(x))*3];x-=int(x);y-=int(y);
  for(int c=0;c<3;c++,p++)rgb[c]=((1-x)*p[0]+x*p[3])*(1-y)+((1-x)*p[3*w]+x*p[3*w+3])*y;
 }
};
// Same decoded frame as the foreground. Low-pass the cover crop before enlargement.
// p = blur in 1080 units, ambient lift, opacity, foreground zoom, focus x, focus y.
API void backdrop(U *dst,int W,int H,const U*src,int sw,int sh,const double *p){
 double opacity=sat(p[2]);
 if(opacity<=0)return;
 double zoom=1.+.18*max(0.,p[3]-1.);
 double follow=sat(p[3]-1.)*.38;
 Blur b(src,sw,sh,W,H,max(4.,p[0]*min(W,H)/1080.),true,zoom,
        .5+(p[4]-.5)*follow,.5+(p[5]-.5)*follow);
 double gain=.66+.38*sat(p[1]);
 parallel_rows(0,H,240,[&](int y0,int y1){
  for(int y=y0;y<y1;y++){
   U *q=dst+size_t(y)*W*3;
   double v=(y+.5)/H;
   for(int x=0;x<W;x++){
    double rgb[3];b.get((x+.5)/W,v,rgb);
    double luma=.2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
    for(int c=0;c<3;c++,q++){
     double col=gain*(.82*rgb[c]+.18*luma);
     *q=int(.5+clamp(opacity>=1.?col:*q+(col-*q)*opacity,0.,255.));
    }
   }
  }
 });
}
// Signed distance shadow stack: soft ambient, directional key, contact occlusion (LUT-accelerated).
API void depth(U*dst,int W,int H,const double*p){
 std::call_once(g_lut_once,init_gauss_lut);
 double X=p[0],Y=p[1],A=p[2],B=p[3],R=clamp(p[4],0.,min(A,B)*.5),k=min(W,H)/1080.;
 double op=sat(p[5])*p[6],light=p[7],pad=k*132;
 if(op<.001 || A<2||B<2 ||(X<=0&&Y<=0&&X+A>=W&&Y+B>=H&&R<1))return;
 const double inv36=1./(36.*k),inv14=1./(14.*k),inv3=1./(3.*k);
 const double l0=1.-light*.37,l1=1.-light*.45,l2=1.-light*.53;
 int y_start=max(0,int(Y-pad*.75)),y_end=min(H,int(Y+B+pad));
 int x_start=max(0,int(X-pad)),x_end=min(W,int(X+A+pad));
 parallel_rows(y_start,y_end,220,[&](int y0,int y1){
  for(int y=y0;y<y1;y++){
   double v=y+.5-Y-B*.5;
   for(int x=x_start;x<x_end;x++){
    if(abs(v)<B*.5-R-1 && x>X+1 && x<X+A-2){x=int(X+A-2);continue;}
    double u=x+.5-X-A*.5,d=dist(u,v,A*.5,B*.5,R);
    if(d<-.5)continue;
    double soft=dist(u,v-24*k,A*.5,B*.5,R);
    double s0=max(0.,soft)*inv36;
    if(s0>=4.25 && d>=14.*k*4.25)continue;
    double a=fast_gauss(s0)*.19+fast_gauss(max(0.,soft*.46+d*.54)*inv14)*.13+fast_gauss(max(0.,d-2*k)*inv3)*.135;
    double opa=op*a;
    if(opa<=.0008)continue;
    U *q=dst+(y*W+x)*3;
    q[0]=int(.5+q[0]*(1.-sat(opa*l0)));
    q[1]=int(.5+q[1]*(1.-sat(opa*l1)));
    q[2]=int(.5+q[2]*(1.-sat(opa*l2)));
   }
  }
 });
}
API void frost(U *dst,int W,int H,const double*p){
 double X=p[0],Y=p[1],A=p[2],B=p[3],R=clamp(p[4],0.,min(A,B)*.5),op=sat(p[5]),k=min(W,H)/1080.;
 if(op<.001||A<2||B<2)return;
 Blur b(dst,W,H,W,H,max(4.,k*p[14]),false);
 for(int y=max(0,int(Y));y<min(H,int(ceil(Y+B)));y++)for(int x=max(0,int(X));x<min(W,int(ceil(X+A)));x++){
  double u=(x+.5-X)/A,v=(y+.5-Y)/B,d=dist((u-.5)*A,(v-.5)*B,A*.5,B*.5,R);
  if(d>.5)continue;
  double rgb[3];b.get((x+.5)/W,(y+.5)/H,rgb);
  double f=sat(u*.24+v*.76),a=sat(p[12]*(1.1-.22*f));
  double shine=(.07+.24*p[13])*sq(sat(1-v*3.6));
  double rim=sat(d+max(1.,1.7*k))*(.36+.51*p[13])*(1.-.68*v);
  for(int c=0;c<3;c++){
   double col=p[6+c]*(1-f)+p[9+c]*f;
   double val=rgb[c]+a*(col-rgb[c]);
   rgb[c]=val+(255-val)*sat(shine+rim);
  }
  tint(dst+(y*W+x)*3,rgb,op*sat(.5-d));
 }
}
// Commercial-free font resolver (SIL OFL 1.1 / Apache 2.0 / Free Commercial CJK & UI fonts).
// Never selects non-commercial system fonts such as Microsoft YaHei, SimHei, SimSun, or PingFang.
namespace {
 std::once_flag g_font_once;
 wchar_t g_fonts[3][64]={};
 char g_font_files[3][1024]={};

 CFStringRef cf_name(const wchar_t *name){
  return CFStringCreateWithBytes(kCFAllocatorDefault,(const UInt8*)name,
   CFIndex(wcslen(name)*sizeof(wchar_t)),
   sizeof(wchar_t)==4?kCFStringEncodingUTF32LE:kCFStringEncodingUTF16LE,false);
 }
 bool family_matches(CTFontRef font, CFStringRef want){
  CFStringRef family=CTFontCopyFamilyName(font);
  CFStringRef full=CTFontCopyFullName(font);
  bool ok=(family && CFStringCompare(family,want,kCFCompareCaseInsensitive)==kCFCompareEqualTo)
       || (full && CFStringCompare(full,want,kCFCompareCaseInsensitive)==kCFCompareEqualTo);
  if(family)CFRelease(family);
  if(full)CFRelease(full);
  return ok;
 }
 bool has_family(const wchar_t *name){
  CFStringRef want=cf_name(name);
  if(!want)return false;
  CTFontRef font=CTFontCreateWithName(want,12,nullptr);
  bool ok=font && family_matches(font,want);
  if(font)CFRelease(font);
  CFRelease(want);
  return ok;
 }
 void remember_file(int role,const wchar_t *name){
  CFStringRef want=cf_name(name);
  if(!want)return;
  CTFontRef font=CTFontCreateWithName(want,12,nullptr);
  if(font && family_matches(font,want)){
   CFURLRef url=(CFURLRef)CTFontCopyAttribute(font,kCTFontURLAttribute);
   if(url){
    CFStringRef path=CFURLCopyFileSystemPath(url,kCFURLPOSIXPathStyle);
    if(path){
     CFStringGetCString(path,g_font_files[role],sizeof(g_font_files[role]),kCFStringEncodingUTF8);
     CFRelease(path);
    }
    CFRelease(url);
   }
  }
  if(font)CFRelease(font);
  CFRelease(want);
 }
 void register_file(const std::string &path){
  CFURLRef url=CFURLCreateFromFileSystemRepresentation(kCFAllocatorDefault,(const UInt8*)path.c_str(),path.size(),false);
  if(!url)return;
  CTFontManagerRegisterFontsForURL(url,kCTFontManagerScopeProcess,nullptr);
  CFRelease(url);
 }
 void register_dir(const std::string &dir){
  DIR *dp=opendir(dir.c_str());
  if(!dp)return;
  while(dirent *ent=readdir(dp)){
   std::string name=ent->d_name;
   if(name.size()<4)continue;
   std::string ext=name.substr(name.size()-4);
   for(char &c:ext) c=char(tolower((unsigned char)c));
   if(ext==".ttf"||ext==".otf"||ext==".ttc") register_file(dir+"/"+name);
  }
  closedir(dp);
 }
 void load_private_fonts(){
  Dl_info info{};
  if(dladdr((const void*)&load_private_fonts,&info) && info.dli_fname){
   std::string dir=info.dli_fname;
   auto slash=dir.find_last_of('/');
   if(slash!=std::string::npos){
    const auto runtime=dir.substr(0,slash+1);
    const auto bundled=runtime+"../fonts/";
    register_file(bundled+"NotoSansSC-VF.ttf");
    register_file(bundled+"NotoSerifSC-VF.ttf");
    register_dir(runtime+"fonts"); // Legacy layout
   }
  }
  if(const char *home=getenv("HOME")) register_dir(std::string(home)+"/Library/Fonts");
  register_dir("/Library/Fonts");
 }
 void init_commercial_fonts(){
  load_private_fonts();
  static const wchar_t * const SANS[]={
   L"Noto Sans SC",L"Source Han Sans SC",L"Noto Sans CJK SC",
   L"HarmonyOS Sans SC",L"Alibaba PuHuiTi 3.0",L"Alibaba PuHuiTi 2.0",
   L"MiSans",L"OPPO Sans",L"Inter",L"Noto Sans",L"Liberation Sans",L"DejaVu Sans",nullptr};
  static const wchar_t * const SERIF[]={
   L"Noto Serif SC",L"Source Han Serif SC",L"Noto Serif CJK SC",
   L"Source Han Sans SC",L"Noto Sans SC",L"DejaVu Serif",L"Liberation Serif",nullptr};
  static const wchar_t * const MONO[]={
   L"JetBrains Mono",L"Cascadia Mono",L"DejaVu Sans Mono",
   L"Liberation Mono",L"Noto Sans Mono",L"Noto Sans SC",nullptr};
  const wchar_t * const *lists[3]={SANS,SERIF,MONO};
  for(int r=0;r<3;r++){
   for(int i=0;lists[r][i];i++){
    if(has_family(lists[r][i])){
     wcsncpy(g_fonts[r],lists[r][i],63);
     remember_file(r,lists[r][i]);
     break;
    }
   }
   if(!g_fonts[r][0]) wcsncpy(g_fonts[r],r==2?L"DejaVu Sans Mono":L"Noto Sans SC",63);
  }
 }
 const wchar_t* pick_font(int role){
  std::call_once(g_font_once,init_commercial_fonts);
  return g_fonts[clamp(role,0,2)];
 }
}

API int fontFamily(int role,wchar_t *out,int cap){
 const wchar_t *f=pick_font(role);
 if(!f||!f[0])return 0;
 if(out&&cap>0){wcsncpy(out,f,cap-1);out[cap-1]=0;}
 return 1;
}

API int fontFile(int role,char *out,int cap){
 pick_font(role);
 const char *path=g_font_files[clamp(role,0,2)];
 if(!path[0])return 0;
 if(out&&cap>0){strncpy(out,path,cap-1);out[cap-1]=0;}
 return 1;
}

static void draw_line(CGContextRef ctx, CTFontRef font, const wchar_t *str, CGFloat x, CGFloat baseline){
 CFStringRef text=cf_name(str);
 if(!text)return;
 CFStringRef keys[]={kCTFontAttributeName,kCTForegroundColorAttributeName};
 CGColorRef white=CGColorCreateGenericRGB(1,1,1,1);
 CFTypeRef values[]={font,white};
 CFDictionaryRef attrs=CFDictionaryCreate(kCFAllocatorDefault,(const void**)keys,(const void**)values,2,
  &kCFTypeDictionaryKeyCallBacks,&kCFTypeDictionaryValueCallBacks);
 CFAttributedStringRef attr=CFAttributedStringCreate(kCFAllocatorDefault,text,attrs);
 CTLineRef line=CTLineCreateWithAttributedString(attr);
 CGContextSetTextPosition(ctx,x,baseline);
 CTLineDraw(line,ctx);
 CFRelease(line);CFRelease(attr);CFRelease(attrs);CFRelease(text);CGColorRelease(white);
}

// Rasterize each title/glyph with 2x supersampled commercial-free typography.
// Output is a top-left single-channel mask, matching the Windows glyph ABI.
// align bit 0: left-aligned; bits 1..2: font role (0=sans, 1=serif, 2=mono).
API int glyph(U *dst,int W,int H,const wchar_t *str,int size,int weight,int align){
 if(W<=0||H<=0||!str||!dst)return 0;
 const int left=align&1, role=(align>>1)&3;
 const wchar_t *face=pick_font(role);
 const int scale=(W*H<=2048*512)?2:1;
 const int SW=W*scale, SH=H*scale;
 memset(dst,0,size_t(W)*H);
 CFStringRef faceName=cf_name(face);
 if(!faceName)return 0;
 std::vector<U> px(size_t(SW)*SH*4);
 CGColorSpaceRef space=CGColorSpaceCreateDeviceRGB();
 for(int s=size;s>=4;s--){
  CTFontRef font=CTFontCreateWithName(faceName, s*scale, nullptr);
  // Variable fonts such as NotoSansSC[wght].ttf default to Thin. Pin the requested weight.
  int axis=0x77676874; // 'wght'
  float wght=float(weight>0?weight:400);
  CFNumberRef axisNum=CFNumberCreate(kCFAllocatorDefault,kCFNumberIntType,&axis);
  CFNumberRef wghtNum=CFNumberCreate(kCFAllocatorDefault,kCFNumberFloatType,&wght);
  CFDictionaryRef vars=CFDictionaryCreate(kCFAllocatorDefault,(const void**)&axisNum,(const void**)&wghtNum,1,&kCFTypeDictionaryKeyCallBacks,&kCFTypeDictionaryValueCallBacks);
  const void *varKeys[]={kCTFontVariationAttribute};
  const void *varVals[]={vars};
  CFDictionaryRef attrsVar=CFDictionaryCreate(kCFAllocatorDefault,varKeys,varVals,1,&kCFTypeDictionaryKeyCallBacks,&kCFTypeDictionaryValueCallBacks);
  CTFontDescriptorRef baseDesc=CTFontCopyFontDescriptor(font);
  CTFontDescriptorRef desc=CTFontDescriptorCreateCopyWithAttributes(baseDesc,attrsVar);
  CTFontRef weighted=CTFontCreateWithFontDescriptor(desc,s*scale,nullptr);
  CFRelease(desc);CFRelease(baseDesc);CFRelease(attrsVar);CFRelease(vars);CFRelease(wghtNum);CFRelease(axisNum);
  if(weighted){CFRelease(font);font=weighted;}
  else if(weight>=600){
   CTFontRef bold=CTFontCreateCopyWithSymbolicTraits(font, s*scale, nullptr, kCTFontBoldTrait, kCTFontBoldTrait);
   if(bold){CFRelease(font);font=bold;}
  }
  CFStringRef text=cf_name(str);
  CFStringRef keys[]={kCTFontAttributeName};
  CFTypeRef values[]={font};
  CFDictionaryRef attrs=CFDictionaryCreate(kCFAllocatorDefault,(const void**)keys,(const void**)values,1,
   &kCFTypeDictionaryKeyCallBacks,&kCFTypeDictionaryValueCallBacks);
  CFAttributedStringRef attr=CFAttributedStringCreate(kCFAllocatorDefault,text,attrs);
  CTLineRef line=CTLineCreateWithAttributedString(attr);
  CGFloat ascent=0,descent=0,leading=0;
  double width=CTLineGetTypographicBounds(line,&ascent,&descent,&leading);
  double height=ascent+descent;
  bool ok=(width<=SW-scale && height<=SH) || s==4;
  if(ok){
   memset(px.data(),0,px.size());
   CGContextRef ctx=CGBitmapContextCreate(px.data(),SW,SH,8,SW*4,space,kCGImageAlphaPremultipliedLast);
   if(ctx){
    CGContextSetRGBFillColor(ctx,0,0,0,1);
    CGContextFillRect(ctx,CGRectMake(0,0,SW,SH));
    CGContextSetTextMatrix(ctx,CGAffineTransformIdentity);
    CGFloat x=left?0:CGFloat((SW-width)*0.5);
    // Bitmap context origin is lower-left. Place the line so the Windows top-left mask stays upright.
    CGFloat baseline=CGFloat((SH-height)*0.5+descent);
    draw_line(ctx,font,str,x,baseline);
    CGContextRelease(ctx);
   }
   if(scale==2){
    for(int y=0;y<H;y++){
     // CGBitmapContext stores the first row at the top. Drawing still uses a lower-left origin.
     const U *r0=px.data()+size_t(y*2)*SW*4;
     const U *r1=px.data()+size_t(y*2+1)*SW*4;
     for(int x=0;x<W;x++){
      const U *p00=r0+x*8,*p01=p00+4,*p10=r1+x*8,*p11=p10+4;
      int lum=(p00[0]+2*p00[1]+p00[2]+p01[0]+2*p01[1]+p01[2]+p10[0]+2*p10[1]+p10[2]+p11[0]+2*p11[1]+p11[2]+8)>>4;
      dst[y*W+x]=U(min(255,lum));
     }
    }
   }else{
    for(int y=0;y<H;y++){
     const U *row=px.data()+size_t(y)*SW*4;
     for(int x=0;x<W;x++){
      const U *p=row+x*4;
      dst[y*W+x]=U((p[0]+2*p[1]+p[2]+2)>>2);
     }
    }
   }
  }
  CFRelease(line);CFRelease(attr);CFRelease(attrs);CFRelease(text);CFRelease(font);
  if(ok)break;
 }
 CGColorSpaceRelease(space);
 CFRelease(faceName);
 return 1;
}

API void ink(U *dst,int W,int H,const U*mask,int w,int h,const double *p){
 int x0=round(p[0]),y0=round(p[1]);
 for(int y=max(0,-y0);y<min(h,H-y0);y++)for(int x=max(0,-x0);x<min(w,W-x0);x++){
  int a=mask[y*w+x];if(a)tint(dst+((y+y0)*W+x+x0)*3,p+3,sat(p[2])*a/255.);
 }
}
struct SX{int i,f;};
API void panel(U *dst,int W,int H,const U *src,int w,int h,const double *p){
 double X=p[0],Y=p[1],A=p[2],B=p[3],R=clamp(p[4],0.,min(A,B)*.5),op=sat(p[5]);
 if(op<=0||A<2||B<2)return;
 double z=p[6],fx=p[7],fy=p[8],sz=min(W,H)/1080.,cx=X+A*.5,cy=Y+B*.5;
 double scale=max(A/w,B/h)*z;
 double left=clamp(fx*w-A*p[9]/scale,0.,max(0.,w-A/scale)),top=clamp(fy*h-B*p[10]/scale,0.,max(0.,h-B/scale));
 int x0=max(0,int(floor(X))),x1=min(W,int(ceil(X+A))),y0=max(0,int(floor(Y))),y1=min(H,int(ceil(Y+B)));
 if(x1<=x0||y1<=y0)return;
 vector<SX> xx(x1-x0);
 for(int x=x0;x<x1;x++){
  double u=clamp(left+(x+.5-X)/scale-.5,0.,w-1.00001);
  xx[x-x0]={int(u)*3,int((u-int(u))*256)};
 }
 // Interior samples are opaque and have zero rim. Preserve the exact fixed-point kernel.
 const double inset=R+max(2.,2*sz)+1.;
 const int begin=max(x0,int(ceil(X+inset))),end=min(x1,int(floor(X+A-inset)));
 const bool identity=X==0 && left==0 && scale==1 && end<w;
 parallel_rows(y0,y1,260,[&](int ry0,int ry1){
  for(int y=ry0;y<ry1;y++){
   double v=clamp(top+(y+.5-Y)/scale-.5,0.,h-1.00001);
   int vf=int((v-int(v))*256);
   const U *row=src+int(v)*w*3;
   for(int x=x0;x<x1;x++){
    if(x==begin && begin<end && op==1 && y>=Y+inset && y+1<=Y+B-inset){
     U *q=dst+3*(W*y+x);
     if(identity && !vf) memcpy(q,row+3*x,(end-x)*3);
     else for(int j=x;j<end;j++,q+=3){
      auto [i,f]=xx[j-x0];const U *s=row+i,*t=s+w*3;
      for(int c=0;c<3;c++)
       q[c]=(((s[c]*(256-f)+s[c+3]*f)*(256-vf)+(t[c]*(256-f)+t[c+3]*f)*vf)+32768)>>16;
     }
     x=end-1;continue;
    }
    auto [i,f]=xx[x-x0];const U *s=row+i,*t=s+w*3;U *q=dst+3*(W*y+x);
    double d=dist(x+.5-cx,y+.5-cy,A*.5,B*.5,R);
    if(d>.5)continue;
    double a=op*sat(.5-d),rim=sat(d+1.7*sz)*.34*sat(R/8);
    for(int c=0;c<3;c++){
     int u=(((s[c]*(256-f)+s[c+3]*f)*(256-vf)+(t[c]*(256-f)+t[c+3]*f)*vf)+32768)>>16;
     q[c]=(a>.99999&&rim==0)?u:int(.5+q[c]*(1-a)+a*(u+(255-u)*rim));
    }
   }
  }
 });
 // Restrained tactile pointer ripple: crisp neutral hairline ring with subtle dark keyline halo.
 for(int j=0;j<(int)p[11];j++){
  double xx=X+(p[12+j*3]*w-left)*scale,yy=Y+(p[13+j*3]*h-top)*scale,u=p[14+j*3];
  double rad=(10+36*(1-pow(1-u,3)))*sz;
  double fade=op*pow(max(0.,1-u),1.35);
  for(int y=max(y0,int(yy-rad-5));y<min(y1,int(yy+rad+6));y++)for(int x=max(x0,int(xx-rad-5));x<min(x1,int(xx+rad+6));x++){
   if(dist(x-cx,y-cy,A*.5,B*.5,R)>0)continue;
   double d=sqrt(sq(x-xx)+sq(y-yy));
   double halo=fade*.42*sat(2.6*sz+.5-abs(d-rad));
   double ring=fade*.86*sat(1.35*sz+.5-abs(d-rad));
   double veil=fade*(d<rad?.055*(1-d/max(1.,rad)):0.);
   double a=sat(ring+veil);
   U *q=dst+3*(W*y+x);
   for(int c=0;c<3;c++)q[c]=int(q[c]*(1-halo)+14*halo+.5);
   q[0]=int(.5+q[0]*(1-a)+246*a);q[1]=int(.5+q[1]*(1-a)+249*a);q[2]=int(.5+q[2]*(1-a)+255*a);
  }
 }
}
// Contrast-normalized arrow template. Both dark-on-light and light-on-dark pointers.
API void locate(const U *im,const U *prev,int W,int H,double *out){
 double best=0,bx=0,by=0,bsize=0,ax=0,ay=0,weight=0; int count=0;
 for(int y=0;y<H;y+=3)for(int x=0;x<W;x+=3){
  if(abs(im[y*W+x]-prev[y*W+x])>36){ax+=x;ay+=y;weight++;}
 }
 for(int y=0;y<H-10;y++)for(int x=0;x<W-8;x++){
  const U *q=im+y*W+x;
  if(abs(q[W]-q[W+2])<66 && abs(q[W*4]-q[W*4+2])<72)continue;
  if(abs(q[W]-q[W*7])>100)continue;
  for(int h:{10,12,15,18,22,26,32,38,46}){
   if(y+h>=H||x+h>=W)break;
   int width=max(1,int(h*.081+.5)),in=0,edge=0,mismatch=0,k=0;
   int sign=q[W*5+width+1]>q[W*5]?1:-1;
   for(int v=max(3,width*2+1);v<h*.69;v++){
    auto row=q+v*W;int end=int(.88*v+.5);
    int a=row[0],b=row[min(end-1,width+1)],e=row[end],m=row[max(1,end-width-1)];
    int d=sign*(b-a),dd=sign*(m-e);
    if(d<55||dd<25)mismatch++;
    edge+=min(175,d)+min(175,dd);
    in+=abs(b-m);k++;
   }
   if(k<3||mismatch>k*.48)continue;
   double score=(edge*.5-in*.25)/k-50.*mismatch/k+min(16,k)*1.4;
   if(score>best){best=score;bx=x;by=y;bsize=h;}
  }
 }
 out[0]=bx;out[1]=by;out[2]=best;out[3]=bsize;out[4]=weight?ax/weight:0;out[5]=weight?ay/weight:0;out[6]=weight*9/(W*H);
}

// FRAME 3.3. All drawing targets the same RGB buffer as the camera compositor.
API void shape(U* dst,int W,int H,const double*p){
 // center, dimensions, radius, opacity, border thickness (0=fill), rgb, rotation
 double u=p[0],v=p[1],a=p[2]*.5,b=p[3]*.5,r=clamp(p[4],0.,min(a,b)),q=sat(p[5]),stroke=p[6];
 if(q<=0||a<=0||b<=0)return;
 double cs=cos(p[10]),sn=sin(p[10]),rx=abs(cs)*a+abs(sn)*b+2,ry=abs(sn)*a+abs(cs)*b+2;
 for(int y=max(0,int(v-ry));y<min(H,int(v+ry+1));y++)for(int x=max(0,int(u-rx));x<min(W,int(u+rx+1));x++){
  double xx=x+.5-u,yy=y+.5-v;
  double d=dist(cs*xx+sn*yy,cs*yy-sn*xx,a,b,r);
  double alpha=sat(.5-d);if(stroke>0)alpha*=sat(d+stroke+.5);
  if(alpha>0)tint(dst+(y*W+x)*3,p+7,q*alpha);
 }
}
inline double segDist(double px,double py,double ax,double ay,double bx,double by){
 double vx=bx-ax,vy=by-ay,wx=px-ax,wy=py-ay;
 double len2=vx*vx+vy*vy;
 double t=len2>1e-9?sat((wx*vx+wy*vy)/len2):0.;
 double dx=wx-t*vx,dy=wy-t*vy;
 return sqrt(dx*dx+dy*dy);
}

// Unified SDF editorial leader arrow: zero vertex overlap, subtle ambient shadow + dark keyline + crisp vector core.
// p = [tip_x, tip_y, elbow_x, elbow_y, tail_x, tail_y, half_width, wing_len, wing_angle, opacity, r, g, b, keyline]
API void arrow(U* dst,int W,int H,const double*p){
 double tx=p[0],ty=p[1],ex=p[2],ey=p[3],ox=p[4],oy=p[5];
 double hw=max(.5,p[6]),wlen=max(2.,p[7]),ang=p[8],op=sat(p[9]),key=max(0.,p[13]);
 if(op<=.001)return;
 double theta=atan2(ey-ty,ex-tx);
 double w1x=tx+cos(theta-ang)*wlen,w1y=ty+sin(theta-ang)*wlen;
 double w2x=tx+cos(theta+ang)*wlen,w2y=ty+sin(theta+ang)*wlen;
 bool has_elbow=(sq(ox-ex)+sq(oy-ey))>.25;
 double pad=hw+key+6.;
 int x0=max(0,int(floor(min({tx,ex,ox,w1x,w2x})-pad))),x1=min(W,int(ceil(max({tx,ex,ox,w1x,w2x})+pad)));
 int y0=max(0,int(floor(min({ty,ey,oy,w1y,w2y})-pad))),y1=min(H,int(ceil(max({ty,ey,oy,w1y,w2y})+pad+3.)));
 const double dark[]={11,14,22},shd[]={4,6,12};
 auto field=[&](double x,double y){
  double d=segDist(x,y,tx,ty,ex,ey);
  if(has_elbow)d=min(d,segDist(x,y,ex,ey,ox,oy));
  d=min(d,segDist(x,y,tx,ty,w1x,w1y));
  d=min(d,segDist(x,y,tx,ty,w2x,w2y));
  return d;
 };
 for(int y=y0;y<y1;y++)for(int x=x0;x<x1;x++){
  double px=x+.5,py=y+.5;
  double ds=field(px,py-1.8)-hw;
  U *q=dst+3*(W*y+x);
  if(ds<2.6){
   double sa=op*.24*exp(-.5*sq(max(0.,ds)/1.35));
   if(sa>.002)tint(q,shd,sa);
  }
  double d=field(px,py)-hw;
  if(key>0 && d<key+.5){
   double ka=op*.78*sat(key+.5-d);
   if(ka>.002)tint(q,dark,ka);
  }
  if(d<.5){
   double fa=op*sat(.5-d);
   if(fa>.002)tint(q,p+10,fa);
  }
 }
}

API void focusMask(U* dst,int W,int H,const double*p){
 // panel rect/radius, focused rect, opacity, dim, line, RGB, feather, redact
 int left=max(0,(int)p[0]),right=min(W,(int)ceil(p[0]+p[2])),top=max(0,(int)p[1]),bottom=min(H,(int)ceil(p[1]+p[3]));
 double a=p[2]/2,b=p[3]/2,op=sat(p[10]),bg[]={6,8,15};
 for(int y=top;y<bottom;y++)for(int x=left;x<right;x++){
  if(dist(x+.5-p[0]-a,y+.5-p[1]-b,a,b,p[4])>0)continue;
  double d=dist(x+.5-p[5],y+.5-p[6],p[7]/2,p[8]/2,p[9]);
  U* px=dst+3*(W*y+x);
  double v=sat(d/max(.5,p[16])); v*=v*(3-2*v);
  if(p[17])tint(px,bg,sat(.5-d));else if(v>0)tint(px,bg,op*v*p[11]);
  if(p[12]>0){
   // Precision hairline border centered slightly outside the spotlight aperture with soft micro-glow.
   double bd=abs(d-.5*p[12]);
   if(bd<p[12]*2.8+1.5){
    double glow=op*.16*exp(-.5*sq(bd/max(.8,p[12]*1.35)));
    if(glow>.002)tint(px,p+13,glow);
   }
   if(bd<p[12]*.5+.5){
    tint(px,p+13,op*.88*sat(p[12]*.5+.5-bd));
   }
  }
 }
}
// Pack straight RGB + inverted G-channel matte into single-plane RGBA for zero-filter ProRes 4444 encoding.
API void packRgba(U *dst,const U *rgb,const U *matte,int W,int H){
 parallel_rows(0,H,240,[&](int y0,int y1){
  for(int y=y0;y<y1;y++){
   const U *s=rgb+size_t(y)*W*3,*m=matte+size_t(y)*W*3;
   U *d=dst+size_t(y)*W*4;
   for(int x=0;x<W;x++,s+=3,m+=3,d+=4){
    d[0]=s[0];d[1]=s[1];d[2]=s[2];d[3]=U(255-m[1]);
   }
  }
 });
}

// Studio mascot. Orthographic ray/ellipsoid intersections with a z-buffer per ray,
// rotating head, moving catch lights, soft rim lighting, articulated ear pads and mitts.
struct V3{
 double x,y,z;
 V3 operator+(V3 b)const{return {x+b.x,y+b.y,z+b.z};}
 V3 operator-(V3 b)const{return {x-b.x,y-b.y,z-b.z};}
 V3 operator*(double s)const{return {x*s,y*s,z*s};}
 V3 mul(V3 b)const{return {x*b.x,y*b.y,z*b.z};}
 double dot(V3 b)const{return x*b.x+y*b.y+z*b.z;}
 V3 unit()const{return *this*(1/sqrt(dot(*this)+1.e-14));}
};
struct Egg{V3 center,inv,col; double glow,gloss;};
API void mascot(U*dst,int W,int H,const double*p){
 double size=p[2],alpha=sat(p[3]),clock=p[4],yaw=p[5],roll=p[6],blink=max(.08,p[7]),wave=p[8];
 if(size<3||alpha<.01)return;
 V3 white{231,238,255},black{15,19,44},steel{87,84,154},lemon{255,199,61},accent{p[9],p[10],p[11]};
 vector<Egg> body;
 auto egg=[&](V3 pos,V3 rad,V3 color,double glow=0.,double gloss=.16){
  body.push_back({pos,{1/rad.x,1/rad.y,1/rad.z},color,glow,gloss});
 };
 egg({0,.34,-.11},{.26,.255,.215},white);
 egg({0,.354,.1},{.112,.093,.05},black);
 egg({0,.35,.15},{.048,.045,.02},accent,1.);
 egg({0,-.09,0},{.603,.484,.48},white);
 egg({0,-.067,.183},{.527,.394,.382},black,.02,.32);
 egg({0,-.593,0},{.031,.15,.036},steel);
 egg({0,-.737,0},{.092,.092,.092},accent,.18);
 for(int sign:{-1,1}){
  egg({.565*sign,-.044,-.02},{.125,.213,.18},steel);
  egg({.613*sign,-.05,.015},{.105,.182,.165},accent,.05);
  egg({.174*sign,-.09,.537},{.046,.101*blink,.026},accent,1.0);
  egg({.277*sign,.038,.483},{.059,.021,.022},V3{255,131,156},.75);
  double h=sign==1?wave:0;
  double x=sign*(.364+h*.32),y=.403-.47*h+.03*sin(clock*5+sign);
  egg({x,y,.155},{.117,.128,.116},white);
  egg({x-sign*.084,y-.049,.20},{.057,.065,.06},white);
  egg({.153*sign,.566,-.018},{.103,.064,.138},steel);
 }
 for(int j=-3;j<=3;j++)egg({j*.017,.006-.0027*j*j,.559},{.015,.015,.014},accent,.98);
 double c=cos(yaw),s=sin(yaw),r=cos(roll),v=sin(roll);
 V3 rd{-s,0,c},L=V3{-.46,-.77,.61}.unit(),halfV=(L+V3{0,0,1}).unit();
 int x0=max(0,int(p[0]-size)),x1=min(W,int(p[0]+size+1)),y0=max(0,int(p[1]-size)),y1=min(H,int(p[1]+size+1));
 for(int y=y0;y<y1;y++)for(int x=x0;x<x1;x++){
  double u=(x+.5-p[0])/size,b=(y+.5-p[1])/size,X=u*r+b*v,Y=b*r-u*v;
  V3 origin{X*c,Y,X*s},N;const Egg* hit=nullptr;double z=-10;
  for(auto &e:body){
   V3 a=(origin-e.center).mul(e.inv);if(abs(a.y)>1)continue;
   V3 d=rd.mul(e.inv);
   double A=d.dot(d),B=a.dot(d),D=B*B-A*(a.dot(a)-1);
   if(D<0)continue;
   double k=(sqrt(D)-B)/A;if(k<=z)continue;
   z=k;hit=&e;N=(a+d*k).mul(e.inv);
  }
  if(!hit)continue;
  N=N.unit();double xw=c*N.x+s*N.z;
  V3 n{xw*r-v*N.y,xw*v+r*N.y,c*N.z-s*N.x};
  double lit=.43+.56*sat(n.dot(L)*.74+.26),rim=pow(1-sat(n.z),3.);
  double spec=pow(sat(n.dot(halfV)),48.)*hit->gloss;
  V3 col=hit->col*(lit+(1-lit)*hit->glow)+white*(spec+.15*rim)+accent*(rim*.31*sat(n.x+.5))+steel*(.10*sat(n.y));
  double rgb[]={min(255.,col.x),min(255.,col.y),min(255.,col.z)};
  tint(dst+(W*y+x)*3,rgb,alpha);
 }
}
