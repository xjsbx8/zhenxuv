import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch, call
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'runtime'), str(ROOT)]
import font_audit as audit
import motion
import verify_platform as verify


class MacFonts(unittest.TestCase):
    def test_release_files(self):
        fonts = audit.mac_bundle()
        self.assertEqual(set(fonts), {'sans', 'serif'})
        for path in fonts.values():
            self.assertEqual(path.parent, ROOT / 'fonts')
        self.assertNotEqual(fonts['sans'], fonts['serif'])

    def test_missing_or_untrusted_bundle(self):
        for answer in ({}, {'commercial_safe':False}):
            with patch.object(audit, 'probe', return_value=answer):
                with self.assertRaisesRegex(ValueError, 'NotoSansSC-VF'):
                    audit.mac_bundle()

    def test_registration_scope_and_utf8_byte_count(self):
        cf, core = Mock(), Mock()
        cf.CFURLCreateFromFileSystemRepresentation.side_effect = [61, 62]
        fonts = {k: Path('含 空格') / name for k,(name,_) in audit.MAC_FONTS.items()}
        with patch.object(audit, 'mac_bundle', return_value=fonts), patch.object(audit.ct,'CDLL',side_effect=[cf,core]):
            audit.register_mac_fonts()
        for path in fonts.values():
            buf = str(path).encode('utf8')
            cf.CFURLCreateFromFileSystemRepresentation.assert_any_call(None,buf,len(buf),0)
        self.assertEqual(core.CTFontManagerRegisterFontsForURL.call_args_list, [call(61,1,None),call(62,1,None)])
        self.assertEqual(cf.CFRelease.call_args_list,[call(61),call(62)])

    def test_font_lookup_after_registration(self):
        order=[]
        lib=Mock()
        lib.fontFamily.side_effect=lambda *_: order.append('family')
        motion.native.cache_clear()
        try:
            with patch('host.darwin',return_value=True),patch.object(audit.ct,'CDLL',return_value=lib), \
                    patch.object(audit,'register_mac_fonts',side_effect=lambda:order.append('register')):
                motion.active_fonts()
                motion.active_fonts()
            self.assertEqual(order,['register']+['family']*6)
        finally:
            motion.native.cache_clear()

    def test_verify_rejects_untrusted_or_substituted_face(self):
        for bad_sans,substitute in [(True,False),(False,True)]:
            names=dict(sans='Noto Sans SC',serif='Noto Sans SC' if substitute else 'Noto Serif SC',mono='Mono')
            checks={key:[dict(commercial_safe=not (key=='sans' and bad_sans))] for key in names}
            with patch.object(audit,'sys_darwin',return_value=True),patch.object(motion,'active_fonts',return_value=names),patch.object(audit,'roles',return_value=checks):
                with self.assertRaisesRegex(ValueError,'OFL'):
                    verify.check_fonts(motion,np)

    def test_identical_glyph_masks_fail(self):
        import ctypes
        native=Mock()
        def paint(ptr,*_):
            ctypes.memset(ptr,1,1)
            return 1
        native.glyph.side_effect=paint
        api=Mock()
        api.render_fonts.return_value=({'sans':'Noto Sans SC','serif':'Noto Serif SC'},[])
        api.native.return_value=native
        with patch.object(sys,'platform','darwin'), self.assertRaisesRegex(RuntimeError,'字形'):
            verify.check_fonts(api,np)

    @unittest.skipUnless(sys.platform=='darwin','requires macOS CoreText')
    def test_coretext_real_render(self):
        report=verify.check_fonts(motion,np)
        self.assertEqual(report['fonts']['sans'],'Noto Sans SC')
        self.assertEqual(report['fonts']['serif'],'Noto Serif SC')
        self.assertNotIn('serif',report['font_fallback'])
