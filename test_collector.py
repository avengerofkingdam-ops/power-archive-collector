import unittest, io, zipfile
from collector import norm, year_of, document_type, links, source_allowed, add

class TestCollector(unittest.TestCase):
    def setUp(self): self.source={'name':'広島','url':'https://example.org/results/','priority':1}
    def test_url(self):
        self.assertEqual(norm('https://EXAMPLE.org/結果.pdf?a=1#page=2'),'https://example.org/%E7%B5%90%E6%9E%9C.pdf?a=1')
        self.assertEqual(norm('https://goodlift.info/results/'),'')
        self.assertEqual(norm('javascript:alert(1)'),'')
    def test_year(self): self.assertEqual(year_of('２０２６年度'),2026)
    def test_pdf(self):
        self.assertEqual(document_type(b'%PDF-1.7\n','https://example.org/a','text/plain'),'pdf')
        self.assertEqual(document_type(b'<html>not found</html>','https://example.org/a.pdf','text/html'),'')
    def test_zip(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z: z.writestr('a.txt','a')
        self.assertEqual(document_type(buf.getvalue(),'https://example.org/a','application/zip'),'zip')
        self.assertEqual(document_type(b'PK\x03\x04broken','x','application/zip'),'')
    def test_xlsx(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z: z.writestr('[Content_Types].xml','x');z.writestr('xl/workbook.xml','x')
        self.assertEqual(document_type(buf.getvalue(),'x','application/zip'),'xlsx')
    def test_csv(self): self.assertEqual(document_type('氏名,記録\n山田,100'.encode(),'https://example.org/a.csv','text/csv'),'csv')
    def test_link_filters(self):
        html='<a href="a.pdf">2026大会結果</a><a href="entry.pdf">大会要項</a><a href="https://evil.example/results.pdf">大会結果</a><a href="2025/">2025年度</a><a href="a.pdf#page=2">大会結果</a>'
        found=links(html,self.source['url'],self.source,0)
        self.assertEqual(set(x[0] for x in found),{'https://example.org/results/a.pdf','https://example.org/results/2025/'})
        s={};
        for u,k,l,d in found: add(s,u,self.source,k,l,d)
        self.assertEqual(len(s),2)
    def test_shared_host_scope(self):
        s={'url':'https://example.org/club/results','prefix':'/club/'}
        self.assertFalse(source_allowed('https://example.org/another/result.pdf',s,True))
        self.assertTrue(source_allowed('https://example.org/club/result.pdf',s,True))
    def test_legacy_state_kept(self):
        s={};u=self.source['url'];add(s,u,self.source,'page','first',0);s[u]['state']='saved';add(s,u,self.source,'page','second',0);self.assertEqual(s[u]['state'],'saved')

if __name__=='__main__': unittest.main()
