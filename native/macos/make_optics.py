#!/usr/bin/env python3
"""Build native/macos/optics.mm from the Windows compositor, replacing GDI and Win32 threads."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
src = (ROOT / 'native/windows/optics.cpp').read_text(encoding='utf-8')

src = src.replace(
    '// FRAME Live 3.0. Windows x64. RGB compositor and offline cursor matcher.\n',
    '// FRAME Live 3.0. macOS RGB compositor and offline cursor matcher.\n',
)
src = src.replace('#include <windows.h>\n', '''#include <cstring>
#include <dispatch/dispatch.h>
#include <CoreText/CoreText.h>
#include <CoreGraphics/CoreGraphics.h>
''')
src = src.replace('#define API extern "C" __declspec(dllexport)',
                  '#define API extern "C" __attribute__((visibility("default")))')

old_parallel = ''' struct RowTask {
  void (*fn)(void*,int,int);
  void *ctx;
  int y0,y1;
  SRWLOCK *lock;
  CONDITION_VARIABLE *cv;
  volatile LONG *pending;
 };
 VOID CALLBACK row_worker(PTP_CALLBACK_INSTANCE,PVOID param){
  auto *t=(RowTask*)param;
  t->fn(t->ctx,t->y0,t->y1);
  if(InterlockedDecrement(t->pending)==0){
   AcquireSRWLockExclusive(t->lock);
   WakeAllConditionVariable(t->cv);
   ReleaseSRWLockExclusive(t->lock);
  }
 }
 template<typename F>
 inline void parallel_rows(int y0,int y1,int min_rows,F &&body){
  int total=y1-y0;
  if(total<min_rows){body(y0,y1);return;}
  constexpr int N=4;
  int step=(total+N-1)/N;
  auto thunk=[](void *p,int a,int b){(*static_cast<typename std::remove_reference<F>::type*>(p))(a,b);};
  SRWLOCK lock=SRWLOCK_INIT;
  CONDITION_VARIABLE cv=CONDITION_VARIABLE_INIT;
  volatile LONG pending=0;
  RowTask tasks[N-1];
  for(int i=1;i<N;i++){
   int a=y0+i*step,b=min(y1,a+step);
   if(a>=b)break;
   tasks[i-1]={thunk,(void*)&body,a,b,&lock,&cv,&pending};
   InterlockedIncrement(&pending);
   if(!TrySubmitThreadpoolCallback(row_worker,&tasks[i-1],nullptr)){
    InterlockedDecrement(&pending);
    body(a,b);
   }
  }
  body(y0,min(y1,y0+step));
  AcquireSRWLockExclusive(&lock);
  while(InterlockedCompareExchange(&pending,0,0)>0){
   SleepConditionVariableSRW(&cv,&lock,INFINITE,0);
  }
  ReleaseSRWLockExclusive(&lock);
 }
'''

new_parallel = ''' template<typename F>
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
'''
if old_parallel not in src:
    raise SystemExit('parallel_rows block not found')
src = src.replace(old_parallel, new_parallel)

start = src.index('// Commercial-free font resolver')
end = src.index('API void ink(')
fonts = r'''// Commercial-free font resolver (SIL OFL 1.1 / Apache 2.0 / Free Commercial CJK & UI fonts).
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

'''
src = src[:start] + fonts + src[end:]
if 'windows.h' in src or 'CreateFontW' in src or 'SRWLOCK' in src:
    raise SystemExit('Windows API remains in generated optics.mm')
# dladdr
src = src.replace('#include <CoreGraphics/CoreGraphics.h>\n',
                  '#include <CoreGraphics/CoreGraphics.h>\n#include <dlfcn.h>\n#include <dirent.h>\n#include <cstdlib>\n#include <cctype>\n')
out = ROOT / 'native/macos/optics.mm'
out.write_text(src, encoding='utf-8', newline='\n')
print('wrote', out, 'lines', src.count('\n')+1)
