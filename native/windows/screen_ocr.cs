// Multi-core event-driven Windows WinRT OCR. Zero polling sleep, zero GDI+ global lock.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using Windows.Foundation;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;
using Windows.Storage;
using Windows.Storage.Streams;

class ScreenOCR {
 static T AwaitOp<T>(IAsyncOperation<T> op){
    using(var done = new ManualResetEventSlim(false)){
       op.Completed = (info, status) => done.Set();
       if(((IAsyncInfo)op).Status == AsyncStatus.Started) done.Wait();
       return op.GetResults();
    }
 }
 static List<string> RecognizeFile(OcrEngine engine, string fullPath){
    int idx = int.Parse(Path.GetFileNameWithoutExtension(fullPath));
    var linesOut = new List<string>();
    var json = new JavaScriptSerializer();
    StorageFile sf = AwaitOp(StorageFile.GetFileFromPathAsync(fullPath));
    using(IRandomAccessStream stream = AwaitOp(sf.OpenAsync(FileAccessMode.Read))){
       BitmapDecoder decoder = AwaitOp(BitmapDecoder.CreateAsync(stream));
       using(SoftwareBitmap raw = AwaitOp(decoder.GetSoftwareBitmapAsync(BitmapPixelFormat.Bgra8, BitmapAlphaMode.Ignore))){
          var result = AwaitOp(engine.RecognizeAsync(raw));
          double pw = raw.PixelWidth, ph = raw.PixelHeight;
          foreach(var line in result.Lines){
             if(line.Words.Count == 0) continue;
             double left = double.MaxValue, top = double.MaxValue, right = 0.0, bottom = 0.0;
             foreach(var w in line.Words){
                var r = w.BoundingRect;
                if(r.Left < left) left = r.Left;
                if(r.Top < top) top = r.Top;
                if(r.Right > right) right = r.Right;
                if(r.Bottom > bottom) bottom = r.Bottom;
             }
             double width = right - left, height = bottom - top;
             linesOut.Add(json.Serialize(new {
                i = idx,
                text = line.Text,
                x = left / pw,
                y = top / ph,
                w = width / pw,
                h = height / ph
             }));
          }
       }
    }
    return linesOut;
 }
 static void Run(){
    var lang = OcrEngine.AvailableRecognizerLanguages.OrderByDescending(l => l.LanguageTag.StartsWith("zh")).FirstOrDefault();
    if(lang == null) throw new Exception("Windows OCR language pack missing");
    var files = Directory.GetFiles(Directory.GetCurrentDirectory(), "*.jpg").OrderBy(p => p).ToArray();
    if(files.Length == 0) return;
    int workers = Math.Min(files.Length, Math.Min(8, Math.Max(2, Environment.ProcessorCount / 2)));
    var buckets = new List<string>[files.Length];
    if(workers <= 1){
       var engine = OcrEngine.TryCreateFromLanguage(lang);
       if(engine == null) throw new Exception("Unable to initialize Windows OCR engine");
       buckets[0] = RecognizeFile(engine, Path.GetFullPath(files[0]));
    } else {
       using(var tlEngine = new ThreadLocal<OcrEngine>(() => OcrEngine.TryCreateFromLanguage(lang))){
          Parallel.For(0, files.Length, new ParallelOptions { MaxDegreeOfParallelism = workers }, k => {
             var eng = tlEngine.Value;
             if(eng == null) throw new Exception("Unable to initialize worker Windows OCR engine");
             buckets[k] = RecognizeFile(eng, Path.GetFullPath(files[k]));
          });
       }
    }
    for(int k = 0; k < buckets.Length; k++){
       if(buckets[k] == null) continue;
       foreach(var row in buckets[k]) Console.WriteLine(row);
    }
 }
 static int Main(){
    try {
       Console.OutputEncoding = new System.Text.UTF8Encoding(false);
       Run();
       return 0;
    } catch(Exception ex){
       Console.Error.WriteLine(ex.ToString());
       return 1;
    }
 }
}
