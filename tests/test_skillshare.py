from pathlib import Path
import tempfile
import unittest

from agentscloud.agents import parse_agent
from agentscloud.errors import AgentsCloudError
from agentscloud.skillshare import DIRECTORY, update_catalog


class SkillshareCatalogTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        (self.root / DIRECTORY.parent).mkdir()
        (self.root / ".skillshare/config.yaml").touch()
        self.agent = parse_agent("reviewer.toml", (
            'name = "revisor"\n'
            'description = "Encontre regressões."\n'
            'developer_instructions = "Use referências aos arquivos."\n'
        ).encode("utf-8"))

    def test_generates_one_markdown_file_and_detects_a_stale_catalog(self):
        with self.assertRaisesRegex(AgentsCloudError, "desatualizado"):
            update_catalog(self.root, [self.agent], check=True)
        update_catalog(self.root, [self.agent])
        update_catalog(self.root, [self.agent], check=True)
        generated = self.root / DIRECTORY / "reviewer.md"
        content = generated.read_text(encoding="utf-8")
        self.assertIn('name: "revisor"', content)
        self.assertIn('description: "Encontre regressões."', content)
        self.assertIn("Use referências aos arquivos.", content)

        manual = self.root / DIRECTORY / "manual.md"
        manual.write_text("Agente mantido manualmente.", encoding="utf-8")
        update_catalog(self.root, [])
        self.assertFalse(generated.exists())
        self.assertEqual(manual.read_text(encoding="utf-8"), "Agente mantido manualmente.")

    def test_protects_a_hand_written_file_at_the_generated_path(self):
        folder = self.root / DIRECTORY
        folder.mkdir()
        manual = folder / "reviewer.md"
        manual.write_bytes(b"Manual")
        with self.assertRaisesRegex(AgentsCloudError, "mantido manualmente"):
            update_catalog(self.root, [self.agent])
        self.assertEqual(manual.read_bytes(), b"Manual")
