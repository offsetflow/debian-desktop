"""Regenerate the bundled, private 3px meter glyphs (optional fontTools)."""
from pathlib import Path
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

name='Lumen Thin Meter'
font=FontBuilder(1024,isTTF=True)
cmap={0xE900+i:'bar'+str(i) for i in range(2,27)}
order=['.notdef', *cmap.values()]
font.setupGlyphOrder(order)
font.setupCharacterMap(cmap)
glyphs={'.notdef':TTGlyphPen(None).glyph()}
for height in range(2,27):
    pen=TTGlyphPen(None)
    # At 32 px/em, 32 units == 1 px. The 5 px advance includes a 2 px gutter.
    left,right,bottom,top=32,128,-96,height*32-96
    r=min(44,height*16)
    b=min(22,height*16)
    pen.moveTo((left,bottom+b))
    pen.lineTo((left,top-r))
    pen.qCurveTo((left,top),(left+r,top))
    pen.lineTo((right-r,top))
    pen.qCurveTo((right,top),(right,top-r))
    pen.lineTo((right,bottom+b))
    pen.qCurveTo((right,bottom),(right-b,bottom))
    pen.lineTo((left+b,bottom))
    pen.qCurveTo((left,bottom),(left,bottom+b))
    pen.closePath()
    glyphs['bar'+str(height)]=pen.glyph()
font.setupGlyf(glyphs)
font.setupHorizontalMetrics({k:(160,32 if k!='.notdef' else 0) for k in order})
font.setupHorizontalHeader(ascent=832,descent=-192)
font.setupNameTable({'familyName':name,'styleName':'Regular','fullName':name,
                     'uniqueFontIdentifier':'LumenThinMeter-Regular-1',
                     'psName':'LumenThinMeter-Regular','version':'Version 1.0'})
font.setupOS2(sTypoAscender=832,sTypoDescender=-192,sTypoLineGap=0,
              usWinAscent=832,usWinDescent=192)
font.setupPost(isFixedPitch=1)
font.font.recalcTimestamp=False
font.font['head'].created=font.font['head'].modified=3800000000
target=Path(__file__).parent/'meter-fonts'/'LumenThinMeter.ttf'
target.parent.mkdir(exist_ok=True)
font.save(target)
