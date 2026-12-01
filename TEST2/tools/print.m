#import <AppKit/AppKit.h>
#import <CoreText/CoreText.h>
static const CGFloat pageWidth = 595.28, pageHeight = 841.89, margin = 38;
static const CGFloat width = 519.28;
static NSMutableArray<NSURL *> *diagramURLs;
typedef struct { CGFloat before, after, inset; BOOL code; } Layout;

static NSAttributedString *block(NSArray *entry, CGFloat base, Layout *layout) {
 NSString *kind = entry[0];
 BOOL title = [kind isEqual:@"title"], heading = [kind isEqual:@"heading"];
 BOOL subheading = [kind isEqual:@"subheading"];
 BOOL bullet = [kind isEqual:@"bullet"], note = [kind isEqual:@"note"], code = [kind isEqual:@"code"];
 CGFloat size = title ? 24 : heading ? 15 : subheading ? 12 : note ? 9 : code ? 9.4 : base;
 *layout = (Layout){heading ? 6 : subheading ? 4 : 0, title ? 10 : heading ? 6 : subheading ? 4 : bullet ? 3 : note ? 7 : code ? 9 : 7, code ? 8 : 0, code};
 NSMutableParagraphStyle *style = [[NSMutableParagraphStyle alloc] init];
 style.lineSpacing = code ? 1 : 1.5;
 style.lineBreakMode = NSLineBreakByWordWrapping;
 if (bullet) style.headIndent = 12;
 NSMutableAttributedString *result = [[NSMutableAttributedString alloc] init];
 for (NSArray *run in entry[1]) {
  BOOL mono = [run[0] isEqual:@"mono"], bold = title || heading || subheading || [run[0] isEqual:@"bold"];
  NSFont *font = mono ? [NSFont monospacedSystemFontOfSize:size weight:NSFontWeightRegular] :
                       [NSFont systemFontOfSize:size weight:bold ? NSFontWeightBold : NSFontWeightRegular];
  [result appendAttributedString:[[NSAttributedString alloc] initWithString:run[1] attributes:@{
    NSFontAttributeName:font, NSParagraphStyleAttributeName:style,
    NSForegroundColorAttributeName:[NSColor colorWithWhite:note ? 0.26 : 0.08 alpha:1.0]
  }]];
 }
 return result;
}

static CGFloat render(NSArray *page, CGFloat base, CGContextRef context) {
 CGFloat y = pageHeight - margin;
 for (NSArray *entry in page) {
  if ([entry[0] isEqual:@"diagram"]) {
   NSURL *asset = diagramURLs[[entry[1] unsignedIntegerValue]];
   CGPDFDocumentRef diagram = CGPDFDocumentCreateWithURL((__bridge CFURLRef)asset);
   if (!diagram || CGPDFDocumentGetNumberOfPages(diagram) != 1) {
    fprintf(stderr,"Некорректный PDF диаграммы: %s\n",asset.path.UTF8String);
    exit(3);
   }
   CGPDFPageRef image = CGPDFDocumentGetPage(diagram,1);
   CGRect source = CGPDFPageGetBoxRect(image,kCGPDFMediaBox);
   CGFloat scale = MIN(width/source.size.width, 448/source.size.height);
   CGFloat w = source.size.width * scale, h = source.size.height * scale;
   CGRect target = CGRectMake(margin+(width-w)/2,y-h,w,h);
   if (context) {
    CGContextSaveGState(context);
    CGContextClipToRect(context,target);
    CGContextConcatCTM(context,CGPDFPageGetDrawingTransform(image,kCGPDFMediaBox,target,0,true));
    CGContextDrawPDFPage(context,image);
    CGContextRestoreGState(context);
   }
   CGPDFDocumentRelease(diagram);
   y -= h + 8;
   continue;
  }
  Layout l;
  NSAttributedString *string = block(entry, base, &l);
  CTFramesetterRef fs = CTFramesetterCreateWithAttributedString((__bridge CFAttributedStringRef)string);
  CGFloat innerWidth = width - 2*l.inset;
  CFRange fit;
  CGSize natural = CTFramesetterSuggestFrameSizeWithConstraints(fs, CFRangeMake(0,0), NULL, CGSizeMake(innerWidth, CGFLOAT_MAX), &fit);
  CGFloat height = ceil(natural.height) + 2;
  y -= l.before;
  if (context) {
   if (l.code) {
    CGContextSetGrayFillColor(context, 0.955, 1);
    CGContextFillRect(context, CGRectMake(margin,y-height-2*l.inset,width,height+2*l.inset));
   }
   CGPathRef path = CGPathCreateWithRect(CGRectMake(margin+l.inset,y-height-l.inset,innerWidth,height),NULL);
   CTFrameRef frame = CTFramesetterCreateFrame(fs,CFRangeMake(0,0),path,NULL);
   CFRange visible = CTFrameGetVisibleStringRange(frame);
   if (visible.length < string.length) {
    fprintf(stderr,"Clipped block: %s (%ld/%lu)\n",string.string.UTF8String,visible.length,string.length);
    exit(2);
   }
   CGContextSetTextMatrix(context,CGAffineTransformIdentity);
   CTFrameDraw(frame,context);
   CFRelease(frame);
   CGPathRelease(path);
  }
  y -= height + 2*l.inset + l.after;
  CFRelease(fs);
 }
 return y;
}

int main(int argc, char **argv) {
 @autoreleasepool {
  NSArray *pages = [NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:@(argv[1])] options:0 error:NULL];
  diagramURLs = [NSMutableArray array];
  for (int i=3;i<argc;i++) [diagramURLs addObject:[NSURL fileURLWithPath:@(argv[i])]];
  CGRect box = CGRectMake(0,0,pageWidth,pageHeight);
  NSURL *url = [NSURL fileURLWithPath:@(argv[2])];
  CGContextRef ctx = CGPDFContextCreateWithURL((__bridge CFURLRef)url,&box,NULL);
  if (!ctx) return 4;
  CGFloat base = 11.25;
  for (;base>=9.5;base-=0.25) {
   BOOL fits = YES;
   for (NSArray *p in pages) if (render(p,base,NULL)<45) fits=NO;
   if (fits) break;
  }
  if (base<9.5) {
   for (NSUInteger i=0;i<pages.count;i++) {
    if (render(pages[i],9.5,NULL)<45) {
     fprintf(stderr,"Страница %lu не помещается. Добавьте <!-- pagebreak --> перед абзацем.\n",i+1);
    }
   }
   CGContextRelease(ctx);
   return 1;
  }
  for (NSUInteger i=0;i<pages.count;i++) {
   CGPDFContextBeginPage(ctx,NULL);
   CGFloat bottom = render(pages[i],base,ctx);
   fprintf(stderr,"Page %lu: body %.2f pt, bottom %.2f pt\n",i+1,base,bottom);
   NSAttributedString *footer = [[NSAttributedString alloc] initWithString:
       [NSString stringWithFormat:@"КР № 2   ·   %lu / %lu",i+1,pages.count]
          attributes:@{NSFontAttributeName:[NSFont systemFontOfSize:9], NSForegroundColorAttributeName:[NSColor darkGrayColor]}];
   CTLineRef line = CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)footer);
   CGContextSetTextPosition(ctx, margin, 25);
   CTLineDraw(line,ctx);
   CFRelease(line);
   CGPDFContextEndPage(ctx);
  }
  CGPDFContextClose(ctx);
  CGContextRelease(ctx);
 }
}
