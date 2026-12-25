"""Check dense chronological layouts without touching a real library."""
import ctypes
import json
import sys
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == 'darwin', 'Uses macOS JavaScriptCore')
class TimelineLayoutTests(unittest.TestCase):
    def test_dense_years_stay_chronological_without_card_overlap(self):
        pointer = ctypes.c_void_p
        js = ctypes.CDLL('/System/Library/Frameworks/JavaScriptCore.framework/JavaScriptCore')
        signatures = {
            'JSGlobalContextCreate': ([pointer], pointer),
            'JSStringCreateWithUTF8CString': ([ctypes.c_char_p], pointer),
            'JSEvaluateScript': ([pointer, pointer, pointer, pointer, ctypes.c_int, ctypes.POINTER(pointer)], pointer),
            'JSValueToStringCopy': ([pointer, pointer, ctypes.POINTER(pointer)], pointer),
            'JSStringGetMaximumUTF8CStringSize': ([pointer], ctypes.c_size_t),
            'JSStringGetUTF8CString': ([pointer, ctypes.c_char_p, ctypes.c_size_t], ctypes.c_size_t),
            'JSStringRelease': ([pointer], None), 'JSGlobalContextRelease': ([pointer], None),
        }
        for name, (args, result) in signatures.items():
            function = getattr(js, name)
            function.argtypes, function.restype = args, result
        context = js.JSGlobalContextCreate(None)
        def read(value):
            string = js.JSValueToStringCopy(context, value, None)
            size = js.JSStringGetMaximumUTF8CStringSize(string)
            buffer = ctypes.create_string_buffer(size)
            js.JSStringGetUTF8CString(string, buffer, size)
            js.JSStringRelease(string)
            return buffer.value.decode()
        def evaluate(source):
            string = js.JSStringCreateWithUTF8CString(source.encode())
            error = pointer()
            try:
                value = js.JSEvaluateScript(context, string, None, None, 1, ctypes.byref(error))
                if error.value:
                    raise AssertionError(read(error))
                return read(value)
            finally:
                js.JSStringRelease(string)
        html = (Path(__file__).resolve().parents[1] / 'proseform.html').read_text()
        function = html[html.index('function historyTickStep('):html.index('function makeHorizontalHistory(')]
        try:
            evaluate(function)
            def layout(start, end, events, width):
                return json.loads(evaluate('JSON.stringify(historyHorizontalLayout('+str(start)+','+str(end)+','+json.dumps(events)+','+str(width)+'))'))
            def geometry(result, width, ids):
                placements=result['placements']
                seen=[]
                for card in placements:
                    seen.extend(event['id'] for event in card.get('members', [card.get('event')]))
                    self.assertGreaterEqual(card['left'],0)
                    self.assertLessEqual(card['left']+card['width'],width)
                    self.assertGreaterEqual(card['top'],0)
                    self.assertLessEqual(card['top']+card['height'],result['height'])
                self.assertCountEqual(seen,ids)
                for i,left in enumerate(placements):
                    for right in placements[i+1:]:
                        self.assertFalse(left['left']<right['left']+right['width'] and right['left']<left['left']+left['width'] and
                                         left['top']<right['top']+right['height'] and right['top']<left['top']+left['height'])
            for width in (320,692,900,1600):
                events=[{'id':str(i),'year':2000+(i%3)} for i in range(60)]
                events.extend([{'id':'earlier','year':1955},{'id':'later','year':2099}])
                result=layout(1950,2100,events,width)
                geometry(result,width,[event['id'] for event in events])
                self.assertTrue(any(len(p.get('members',[]))>=60 for p in result['placements']))
                self.assertTrue(any(p.get('event',{}).get('id')=='later' for p in result['placements']))
                self.assertLess(result['axisY'],260)
            ordinary=[{'id':str(year),'year':year} for year in (0,20,40,60,80,100)]
            sparse=layout(0,100,ordinary,1200)
            geometry(sparse,1200,[event['id'] for event in ordinary])
            self.assertTrue(all('event' in item for item in sparse['placements']))
            self.assertTrue(all(item['lane']==0 for item in sparse['placements']))
            close=[{'id':str(year),'year':year} for year in (-10,-5,0,5,10,15)]
            zoomed_out=layout(-500,500,close,900)
            zoomed_in=layout(-10,15,close,900)
            self.assertEqual(len(zoomed_out['placements']),1)
            self.assertEqual(len(zoomed_in['placements']),6)
            self.assertTrue(all('event' in item for item in zoomed_in['placements']))
            same=[{'id':str(i),'year':0} for i in range(64)]
            same_year=layout(-1,1,same,800)
            self.assertEqual(len(same_year['placements']),1)
            geometry(same_year,800,[event['id'] for event in same])
            self.assertEqual(evaluate("historyClusterLabel(-9,-3)"),'−9 to −3')
            self.assertEqual(evaluate("historyClusterLabel(0,0)"),'0')
            self.assertEqual(evaluate("historyClusterLabel(0,10)"),'0–10')
            self.assertEqual(evaluate('historyTickStep(2000,2010,800)'), '1')
            self.assertEqual(evaluate('historyTickStep(2000,2100,800)'), '10')
            self.assertEqual(evaluate('historyHorizontalLayout(2000,2100,[],900).yearAt(450)'), '2050')
            overlapping=[{'id':'past','year':1850,'end_year':1950},{'id':'partial','year':1917,'end_year':1927},{'id':'tie-z','year':1921},{'id':'tie-a','year':1921}]
            partial=layout(1920,1930,overlapping,900)
            geometry(partial,900,[event['id'] for event in overlapping])
            self.assertEqual(evaluate("String(historyOverlaps({year:1850,end_year:1950},1920,1930))"),'true')
            self.assertEqual(evaluate("String(historyOverlaps({year:1900,end_year:1919},1920,1930))"),'false')
            self.assertEqual(evaluate("JSON.stringify([{id:'z',year:0},{id:'a',year:0},{id:'b',year:0,end_year:4}].sort(historyCompare).map(x=>x.id))"),'["a","z","b"]')
            self.assertTrue(all(placement['x']>=partial['margin'] for placement in partial['placements']))

            fitted=json.loads(evaluate('JSON.stringify(historyFitRange([{year:2000},{year:2100}]))'))
            self.assertLess(fitted['start'],2000);self.assertGreater(fitted['end'],2100)
        finally:
            js.JSGlobalContextRelease(context)
