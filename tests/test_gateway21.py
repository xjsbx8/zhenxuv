"""Offline checks, no account or user media required. Run with the AI Python."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import agent as e
import creative21 as c,render_book as book, story19

def flow(action='route',**kwargs):
    res=e.call('frame_flow',dict(action=action,**kwargs))
    if res.get('isError'):raise ValueError(res['content'][0]['text'])
    return json.loads(res['content'][0]['text'])

class Gateway(unittest.TestCase):
    def test_routes(self):
        for primary,extra,ref,expected in [
            ('v.MOV',[],None,'m18_observe'),('v.mov',['a.JPG'],'r.mp4','m18_observe'),
            ('v.mp4',['s.mp4'],None,'m18_observe'),('v.mp4',['s.mov'],'r.mp4','m18_observe'),
            ('v.mov',['s.mkv','p.jpg'],None,'m18_observe'),
            ('a.m4a',['s.mov'],None,'prepare')]:
            opts=dict(speakers=[primary],screens=extra)
            if ref:opts['reference']=ref
            result=flow(**opts)
            self.assertFalse(result['executed'])
            self.assertEqual(result['workflow21']['phase'],expected)

    def test_no_submission(self):
        with patch.object(e.flash,'command',side_effect=AssertionError):
            self.assertEqual(flow(job='a'*32)['workflow21']['phase'],'wait')
            self.assertEqual(flow(speakers=['x.mp4'],phase='scan')['workflow21']['phase'],'scan')

    def test_consent(self):
        opts=dict(speakers=['v.mp4'])
        self.assertEqual(flow(**opts)['workflow21']['skill'],'required')
        self.assertEqual(flow(**opts,scene='ecommerce')['workflow21']['skill'],'commerce')
        self.assertEqual(flow(**opts,scene='off',user_request='做电商带货视频')['workflow21']['skill'],'required')
        with self.assertRaisesRegex(ValueError,'Skill'):flow('create',**opts)
        with self.assertRaisesRegex(ValueError,'approved'):flow('create',job='b'*32,phase='m18_perform')

    def test_unsupported(self):
        self.assertTrue(flow(speakers=['v.mp4'],user_request='加鼠标集群')['workflow21']['unavailable'])
        for opts in [dict(speakers=['v.mov'],screens=['v.mov','a.png']),
                     dict(speakers=['a.mov'],reference=' '),dict(job='b'*32,approved=True),
                     dict(speakers=['v.mp4'],phase='scan',reference='r.mp4')]:
            with self.assertRaises(ValueError):flow(**opts)

    def test_reject_malformed_and_nested(self):
        for s in ['[]','{"approved":true,"approved":false}','{"x":1e999}','{"_project":"x"}',
                  '{"show":true}', '{"background":true}', '{"speakers":["a.mov"]}']:
            with self.assertRaises(ValueError):flow(speakers=['x.mp4'],args_json=s)
        for tool in c.BLOCKED:
            with self.assertRaises(ValueError):flow('create',tool=tool)

    def test_catalog(self):
        import actions18
        a=flow('capabilities')
        self.assertEqual(a['actions'],actions18.ACTION_CATALOG)
        self.assertEqual(set(a['native']),set(e.tools)-c.BLOCKED)
        self.assertIn('frame_portrait',a['native'])
        self.assertIn('frame_tutorial',a['native'])
        self.assertEqual(flow('catalog',tool='frame_motion')['name'],'frame_motion')

    def test_legacy_route(self):
        self.assertEqual(flow('plan',steps=[dict(tool='frame_projects')])['state'],'planned')
        self.assertEqual(flow('create',tool='frame_projects')['route21']['tool'],'frame_projects')

    def test_no_reference(self):
        t=story19.transfer(dict(source_only21=True),'detail')
        self.assertIsNone(t['demo'])
        self.assertIsNone(t['reason'])
        with self.assertRaises(ValueError):story19.transfer(dict(measured=[]),'detail')

    def test_receipt(self):
        with tempfile.TemporaryDirectory() as d,patch.object(e,'PROJECTS',Path(d)):
            job='a'*32
            root=Path(d)/'Flash'/job
            root.mkdir(parents=True)
            data=dict(status='m18_preview_ready',trace21=[dict(shot=1)],aesthetic_audit=dict(passed=False))
            c.record(data,dict(action='m18_preview',skill_path='private'),root)
            book.store(root/'result.json',data)
            row=flow('audit',job=job)
            self.assertEqual(row['shots'],[dict(shot=1)])
            self.assertIsNone(row['next_after_review'])
            self.assertNotIn('private',str(row))
            (root/'workflow21.json').write_text('{}')
            with self.assertRaises(ValueError):flow('audit',job=job)

    def test_draw(self):
        import compose18,numpy as np
        evt=dict(start=0,end=30,layers=[dict(op='ring',rect=[.2,.2,.1,.1],a=.1,b=.75)])
        painter=compose18.scene(evt,'',{})
        base=np.zeros((1920,1080,3),np.uint8)
        self.assertFalse(painter(base.copy(),0).any())
        self.assertTrue(painter(base.copy(),12).any())
        self.assertFalse(painter(base.copy(),27).any())
        self.assertEqual(evt['_used21'],dict(frames=3,ring=1))

        self.assertEqual(evt['_pixels21'],dict(checked=3,changed=1))

    def test_verified_native_action(self):
        import actions18
        shot=dict(take='A01',first=4,last=4,lines=[[0,2,'你好']])
        data=dict(takes={'A01':dict(creative_moments=[dict(sentence_index=4,executable_actions=['sudden_freeze'])])})
        row=dict(take='A01',first=4,action='sudden_freeze')
        for bad in [dict(row,first=5),dict(row,action='object_extract')]:
            with self.assertRaises(ValueError):c.attach(data,[shot],[bad])
        self.assertNotIn('actions',shot)
        c.attach(data,[shot],[row])
        layers,notes,_=actions18.compile_shot_actions(shot,None)
        self.assertEqual([l['op'] for l in layers],['freeze'])
        r=flow(job='a'*32,phase='m18_preview',args_json=json.dumps(dict(brief=dict(choices21=[row]))))
        self.assertEqual(r['workflow21']['phase'],'m18_preview')

    def test_stdio_profiles(self):
        for prof in ('core','minimax-m4','deepseek-v4.1-flash','kimi-k3.2-flash','full'):
            reqs=[('initialize',dict(clientInfo=dict(name='test'),capabilities={})),('tools/list',{}),
                  ('tools/call',dict(name='frame_flow',arguments=dict(action='route',speakers=['v.MOV'])))]
            body=''.join(json.dumps(dict(jsonrpc='2.0',id=i,method=m,params=p))+'\n' for i,(m,p) in enumerate(reqs,1))
            result=subprocess.run([sys.executable,'-B','agent.py'],cwd=ROOT,env=dict(os.environ,FRAME_TOOL_PROFILE=prof),
                 input=body.encode(),capture_output=True,timeout=40,check=True)
            a,b,d=[json.loads(s)['result'] for s in result.stdout.splitlines() if s.strip()]
            self.assertIn('M21.8',a['instructions'])
            self.assertEqual(b['tools'][0]['name'],'frame_flow')
            self.assertIn('create',b['tools'][0]['inputSchema']['properties']['action']['enum'])
            self.assertEqual(json.loads(d['content'][0]['text'])['workflow21']['phase'],'m18_observe')

if __name__=='__main__':unittest.main(verbosity=2)

