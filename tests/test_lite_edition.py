"""The engine-free edition for plugin directories: only what such a directory accepts from an
unverified publisher, and never a reference to a program it does not ship."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LITE = ROOT / "directory" / "enterprise-experts-lite"
ALLOWED_SUFFIXES = {".md", ".txt", ".json", ".yaml", ".yml", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}
ALLOWED_NAMES = {"LICENSE"}
MANIFEST_FIELDS = {"name", "version", "description", "author", "homepage", "repository", "license", "keywords", "icon"}
ENGINE = re.compile(r"`EE\b|enterprise_experts\.py|scripts/ee\b|\bEE (?:evidence|score|validate|discover|graph|bench|research)\b")


def files():
    return sorted(p for p in LITE.rglob("*") if p.is_file())


class LiteEdition(unittest.TestCase):
    def test_only_accepted_file_types_and_no_hooks(self):
        for path in files():
            rel = path.relative_to(LITE).as_posix()
            self.assertTrue(path.suffix.lower() in ALLOWED_SUFFIXES or path.name in ALLOWED_NAMES, rel)
            self.assertNotIn(path.name, {"hooks.json", ".mcp.json", ".lsp.json", "monitors.json"}, rel)
            self.assertNotIn("hooks", path.relative_to(LITE).parts, rel)
            self.assertNotIn("scripts", path.relative_to(LITE).parts, rel)

    def test_text_files_are_plain_utf8_without_a_shebang(self):
        for path in files():
            if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}:
                continue
            data = path.read_bytes()
            self.assertNotIn(b"\x00", data, path.name)
            self.assertFalse(data.startswith(b"#!"), path.name)
            data.decode("utf-8")

    def test_nothing_refers_to_the_engine_as_something_to_run(self):
        for path in files():
            if path.suffix != ".md":
                continue
            text = path.read_text(encoding="utf-8")
            hit = ENGINE.search(text)
            self.assertIsNone(hit, f"{path.relative_to(LITE)}: {hit.group(0) if hit else ''}")

    def test_manifest_has_only_plain_fields(self):
        manifest = json.loads((LITE / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertLessEqual(set(manifest), MANIFEST_FIELDS)
        self.assertEqual(manifest["name"], "enterprise-experts-lite")
        self.assertEqual(sorted(p.name for p in (LITE / ".claude-plugin").iterdir()), ["icon.png", "plugin.json"])
        # The review reads an address in any field as a web address, so the manifest carries none.
        self.assertFalse({"repository", "homepage"} & set(manifest))

    def test_listing_icon_is_a_square_png_of_the_accepted_size(self):
        # The directory asks for .claude-plugin/icon.png: square, 512 to 2048 px a side, under 2 MB.
        data = (LITE / ".claude-plugin" / "icon.png").read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        self.assertEqual(width, height)
        self.assertTrue(512 <= width <= 2048, width)
        self.assertLess(len(data), 2 * 1024 * 1024)

    def test_no_text_the_directory_policy_review_refuses(self):
        # The review matches words (package managers, commands and their options, settings and credentials
        # files, web addresses, hook names, steps that start another agent), not meaning.
        sys.path.insert(0, str(ROOT / "tools"))
        import build_lite
        hits = build_lite.policy_hits(LITE)
        self.assertEqual(hits, [], "\n".join(f"{rel}:{n} {rule}: {word!r}" for rel, n, rule, word in hits))
        planted = LITE / "skills" / "enterprise-experts-lite" / "references" / "zz-planted.md"
        planted.write_text("Run `npm audit`, read the .env file and notes.yaml, and see https://example.com\n"
                           "Cite `src/orders:42` (file:line) in `<review>/notes` and give the URL.\n", encoding="utf-8")
        try:
            rules = {rule for rel, _, rule, _ in build_lite.policy_hits(LITE) if rel.endswith("zz-planted.md")}
        finally:
            planted.unlink()
        self.assertEqual(rules, {"package manager or tool command", "settings or credentials file", "web address",
                                 "file name or bare domain", "host and port", "link scheme",
                                 "link word or placeholder"})

    def test_no_other_images_or_fonts_and_no_download_or_install_text(self):
        # The only image is the listing icon the directory asks for.
        media = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg", ".ttf", ".otf", ".woff", ".woff2"}
        risky = re.compile(r"\bnpx\b|\buvx\b|\bbunx\b|pip3? install|npm (?:i|install)\b|curl |wget |git clone|"
                           r"/plugin install|https?://|[Dd]ownload")
        for path in files():
            rel = path.relative_to(LITE).as_posix()
            if rel != ".claude-plugin/icon.png":
                self.assertNotIn(path.suffix.lower(), media, rel)
            if path.suffix == ".md":
                hit = risky.search(path.read_text(encoding="utf-8"))
                self.assertIsNone(hit, f"{rel}: {hit.group(0) if hit else ''}")
        self.assertTrue((ROOT / "docs" / "images" / "lite-plugin-icon.png").is_file())

    def test_skill_has_its_frontmatter_and_every_reference_it_names(self):
        skill = LITE / "skills" / "enterprise-experts-lite"
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: enterprise-experts-lite\n"))
        description = re.search(r'(?m)^description: "(.*)"$', text).group(1)
        self.assertLessEqual(len(description), 1024)
        for ref in set(re.findall(r"`((?:references|assets)/[\w.-]+\.md)`", text)):
            self.assertTrue((skill / ref).is_file(), ref)

    def test_the_user_is_told_what_this_edition_cannot_check(self):
        skill = LITE / "skills" / "enterprise-experts-lite"
        self.assertIn("not checked by an independent program", (skill / "SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("No independent program validated", (skill / "references" / "evidence-and-scoring.md").read_text(encoding="utf-8"))

    def test_generated_files_match_the_full_skill(self):
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "build_lite.py"), "--check"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
