import unittest,copy
from relay import reconcile,safe
A,B='https://example.com/','https://example.org/'
class RelayTests(unittest.TestCase):
    def setUp(self):
        self.state=[]
        self.a={'id':'chrome-a','name':'Demo','collapsed':False,'urls':[A,A,B]}
        self.b=dict(self.a,id='zigzag-a')
    def push(self,side,*groups,blocked=()):
        return reconcile(self.state,side,{'groups':list(groups),'blocked':list(blocked)},['Demo'])
    def pair(self):
        self.push('chrome',self.a)
        self.assertEqual(self.push('zigzag')['changes'],[])
        self.assertEqual(self.push('zigzag')['catalog'],[dict(self.a,id='')])
        self.assertFalse(self.push('zigzag',self.b)['changes'])
    def test_closed_stays_closed(self):
        self.pair()
        self.push('chrome',dict(self.a,urls=[B]))
        for _ in range(3):
            response=self.push('zigzag')
            self.assertFalse(response['changes'])
            self.assertEqual(response['catalog'][0]['urls'],[B])
        reopened=dict(response['catalog'][0],id='new')
        result=reconcile(self.state,'zigzag',dict(groups=[reopened],applied=[reopened],blocked=[]),['*'])
        self.assertEqual(result,dict(conflicts=0,changes=[],catalog=[]))
        self.assertEqual(self.state[0]['ids']['zigzag'],'new')
    def test_shared(self):
        reconcile(self.state,'chrome',dict(groups=[self.a],readonly=[self.a['id']],blocked=[]),['*'])
        self.push('zigzag',self.b)
        self.assertEqual(self.push('zigzag',dict(self.b,urls=[B]))['conflicts'],1)
        self.assertEqual(self.state[0]['data']['urls'],self.a['urls'])
    def test_reverse(self):
        self.pair()
        changed=dict(self.b,urls=[B,A],name='Renamed')
        self.push('zigzag',changed)
        update=self.push('chrome',self.a)['changes']
        self.assertEqual(update,[dict(changed,id='chrome-a')])
        self.assertFalse(self.push('chrome',*update)['changes'])
    def test_forward(self):
        self.pair()
        self.push('chrome',dict(self.a,collapsed=True))
        self.assertFalse(self.push('zigzag',self.b)['changes'])
    def test_concurrent(self):
        self.pair()
        self.push('chrome',dict(self.a,name='Renamed'))
        self.push('zigzag',dict(self.b,urls=[B]))
        self.assertEqual(self.state[0]['data'],dict(name='Renamed',urls=[B],collapsed=False))
    def test_conflict(self):
        self.pair()
        self.push('chrome',dict(self.a,urls=[B]))
        self.assertEqual(self.push('zigzag',dict(self.b,urls=[A]))['conflicts'],1)
    def test_scope(self):
        self.push('chrome',dict(self.a,name='Unrelated'))
        self.assertEqual(self.state,[])
        self.pair()
        self.assertEqual(self.push('chrome')['changes'],[])
        self.assertEqual(self.push('zigzag',blocked=['Demo'])['changes'],[])
    def test_exclusions(self):
        for u in ['https://example.org/?sid=test','file:///tmp/a','https://user@host.org','https://host.org/?access_token=a','https://host.org/#code=foo','https://host.org/reset','http://example.com','https://127.0.0.1/']:
            self.assertFalse(safe(u))
        with self.assertRaises(ValueError): self.push('chrome',dict(self.a,urls=['chrome://settings']))
    def test_quick_edit(self):
        self.pair()
        self.push('zigzag',dict(self.b,name='Updated'))
        change=self.push('chrome',self.a)['changes'][0]
        r=reconcile(self.state,'chrome',dict(applied=[change],groups=[dict(change,name='Again')],blocked=[]),['Demo'])
        self.assertEqual(r['conflicts'],0)
        self.assertEqual(self.state[0]['data']['name'],'Again')
    def test_duplicate_names(self):
        self.push('chrome',self.a,dict(self.a,id='duplicate'))
        self.assertEqual(self.state,[])
if __name__=='__main__':unittest.main()
