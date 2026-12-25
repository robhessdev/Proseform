"""Source-level native wrapper/packaging checks; no app launch or real profile."""
import ast
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

class PublicNativeShellTests(unittest.TestCase):
    def test_native_host_uses_private_pipe_exact_origin_and_no_provider_helper(self):
        shell=(ROOT/'macos/ProseformOpen.swift').read_text()
        self.assertIn('SecRandomCopyBytes',shell)
        self.assertIn('command.arguments = ["--native-parent-fd", "0"]',shell)
        self.assertIn('command.standardInput = lease',shell)
        self.assertIn('FD_CLOEXEC',shell)
        self.assertIn('PFPUBLIC1',shell)
        self.assertIn('location.origin',shell)
        self.assertIn('sessionStorage.setItem',shell)
        self.assertIn('forMainFrameOnly: true',shell)
        self.assertIn('WKWebsiteDataStore(forIdentifier: profileID)',shell)
        self.assertIn('writingToolsBehavior = .none',shell)
        self.assertNotIn('proseform-keychain',shell)
        self.assertNotIn('8785',shell)
        self.assertNotIn('/Users/',shell)

    def test_normal_close_waits_for_save_handshake_then_closes_private_lease(self):
        shell=(ROOT/'macos/ProseformOpen.swift').read_text()
        self.assertIn('__PROSEFORM_NATIVE_PREPARE_CLOSE__',shell)
        self.assertIn('__PROSEFORM_NATIVE_CANCEL_CLOSE__',shell)
        self.assertIn('beginBackendStop()',shell)
        self.assertIn('closeLease()',shell)
        self.assertIn('webViewWebContentProcessDidTerminate',shell)
        self.assertIn('Quit Anyway',shell)
        self.assertNotIn('kill(',shell)
        self.assertNotIn('forceTerminate',shell)

    def test_builder_is_stage_only_public_manifest_and_remapped(self):
        code=(ROOT/'macos/build_open.py').read_text()
        ast.parse(code)
        self.assertIn('proseform-public-v2-mac',code)
        self.assertIn('public-native-edition.json',code)
        self.assertIn('arm64-apple-macos',code)
        self.assertIn('-file-prefix-map',code)
        self.assertIn('--deep',' '.join(code.split()))
        self.assertIn('local_ad_hoc_review_only',code)
        self.assertIn('.expanduser().absolute()',code)
        self.assertNotIn('.expanduser().resolve()',code)
        self.assertNotIn('proseform-keychain',code)
        self.assertNotIn('Developer ID Application:',code)
        self.assertNotIn('Applications/Proseform',code)
