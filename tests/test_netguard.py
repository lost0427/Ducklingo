import tempfile
import unittest
from pathlib import Path

from backend.netguard import AllowlistError, load_policy, policy_for


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.policy = policy_for(
            ["api.openai.com", "example.com:8443", "127.0.0.1:11434"],
            ["youtube.com"],
        )

    def test_domain_matches_exact_and_subdomain(self):
        self.assertTrue(self.policy.allows_provider("https://api.openai.com/v1"))
        self.assertTrue(self.policy.allows_provider("https://v1.api.openai.com/x"))
        self.assertFalse(self.policy.allows_provider("https://api.openai.com.evil.test/v1"))

    def test_port_qualified_domain(self):
        self.assertTrue(self.policy.allows_provider("https://example.com:8443/x"))
        self.assertFalse(self.policy.allows_provider("https://example.com/x"))
        self.assertFalse(self.policy.allows_provider("https://example.com:9443/x"))

    def test_ip_requires_exact_ip_and_port(self):
        self.assertTrue(self.policy.allows_provider("http://127.0.0.1:11434/v1"))
        self.assertFalse(self.policy.allows_provider("http://127.0.0.1/v1"))
        self.assertFalse(self.policy.allows_provider("http://127.0.0.1:11435/v1"))

    def test_provider_and_video_lists_are_separate(self):
        self.assertFalse(self.policy.allows_video("https://api.openai.com/v1"))
        self.assertTrue(self.policy.allows_video("https://www.youtube.com/watch?v=1"))

    def test_rejects_scheme_credentials_and_missing_host(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x", "https://user:pass@api.openai.com/x", "/relative", "https:///x"):
            with self.subTest(url=url):
                self.assertFalse(self.policy.allows_provider(url))

    def test_write_gate_requires_admin_for_ip(self):
        with self.assertRaises(AllowlistError):
            self.policy.require_provider_write("http://127.0.0.1:11434/v1", allow_private=False)
        self.policy.require_provider_write("http://127.0.0.1:11434/v1", allow_private=True)
        with self.assertRaises(AllowlistError):
            self.policy.require_provider_write("http://127.0.0.1:11435/v1", allow_private=True)


class EntryValidationTest(unittest.TestCase):
    def test_ip_entries_require_a_port(self):
        with self.assertRaises(AllowlistError):
            policy_for(["127.0.0.1"], [])

    def test_cidr_and_wildcards_are_rejected(self):
        for entry in ("10.0.0.0/8", "*.example.com", "http://example.com", "example.com/path", "user@example.com"):
            with self.subTest(entry=entry), self.assertRaises(AllowlistError):
                policy_for([entry], [])

    def test_empty_or_missing_section_denies_everything(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertFalse(load_policy(root).allows_provider("https://api.openai.com/v1"))
            (root / "config").mkdir()
            (root / "config" / "config.toml").write_text("[network]\nprovider_hosts = []\n", encoding="utf-8")
            self.assertFalse(load_policy(root).allows_provider("https://api.openai.com/v1"))

    def test_load_policy_reads_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config").mkdir()
            (root / "config" / "config.toml").write_text(
                '[network]\nprovider_hosts = ["api.openai.com"]\nvideo_hosts = ["youtube.com"]\n',
                encoding="utf-8",
            )
            policy = load_policy(root)
            self.assertTrue(policy.allows_provider("https://api.openai.com/v1"))
            self.assertTrue(policy.allows_video("https://youtube.com/watch"))
            self.assertFalse(policy.allows_video("https://api.openai.com/v1"))

    def test_malformed_config_raises(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config").mkdir()
            (root / "config" / "config.toml").write_text(
                '[network]\nprovider_hosts = ["10.0.0.0/8"]\n', encoding="utf-8"
            )
            with self.assertRaises(AllowlistError):
                load_policy(root)


if __name__ == "__main__":
    unittest.main()
