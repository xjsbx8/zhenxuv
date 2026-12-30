"""Offline host negotiation and configuration output."""
import sys, os, unittest, tempfile, json, contextlib, io
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'runtime'),str(ROOT)]
import kimi_flash as adapter

class Models(unittest.TestCase):
    def setUp(self):
        state={k:getattr(adapter,k) for k in ('PROFILE','enabled','adapter','reported')}
        self.addCleanup(vars(adapter).update,state)

    def init(self,name,model='',profile='auto',**exp):
        with patch.dict(os.environ,FRAME_TOOL_PROFILE=profile):
            adapter.configure(dict(clientInfo=dict(name=name,modelId=model),capabilities=dict(experimental=exp)))
            return adapter.summary()

    def test_m4_default(self):
        for name in ('豆包工作','Doubao Work','doubao-desktop'):
            summary=self.init(name)
            self.assertEqual(summary['adapter'],'minimax-m4')
            self.assertFalse(summary['model_reported'])
        self.assertEqual(self.init('local',profile='doubao-flash')['adapter'],'minimax-m4')
        self.assertIsNone(self.init('unrelated')['adapter'])

    def test_model_ids(self):
        for name in ('MiniMax M4','minimax-m4','MiniMax M4 最高','M4'):
            summary=self.init('豆包工作',name)
            self.assertEqual(summary['adapter'],'minimax-m4')
            self.assertTrue(summary['model_reported'])
        self.assertIsNone(self.init('other','MiniMax M40')['adapter'])
        self.assertIsNone(self.init('other','M4')['adapter'])

    def test_explicit_model_and_reconnect(self):
        for name,expected in [('Kimi K3.2 Flash','kimi-k3.2-flash'),('DeepSeek V4.1 Flash','deepseek-v4.1-flash')]:
            self.assertEqual(self.init('doubao',name,'doubao-flash')['adapter'],expected)
        self.assertEqual(self.init('doubao',modelId='minimax-m4')['adapter'],'minimax-m4')
        self.assertIsNone(self.init('doubao','minimax-m4','core')['adapter'])
        self.assertIsNone(self.init('doubao','minimax-m4',toolProfile='full')['adapter'])

    def test_config_outputs(self):
        import setup_live
        with tempfile.TemporaryDirectory() as tmp,patch.object(setup_live,'root',Path(tmp)),patch.object(setup_live.shutil,'which',return_value='ok'),contextlib.redirect_stdout(io.StringIO()):
            setup_live.install('config')
            self.assertEqual({p.name for p in Path(tmp).iterdir()},{'zhenxuv.flash.mcp.json','zhenxuv.mcp.json','zhenxuv.toml.example'})
            data=json.loads((Path(tmp)/'zhenxuv.flash.mcp.json').read_text('utf8'))
            self.assertEqual(data['mcpServers']['zhenxuv']['env']['FRAME_TOOL_PROFILE'],'flash')
