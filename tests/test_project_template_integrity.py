import gzip
import json
from pathlib import Path
import unittest

from build_release import blank_templates
from scripts.reorganize_samples_and_bolero_templates import _parse_bolero_filename


class ProjectTemplateTests(unittest.TestCase):
    def test_native_mixer_buses_survive_template_sanitization(self):
        root = Path(__file__).resolve().parents[1]
        paths = ('templates/template_project.xpj', 'templates/template_drum.xpm')
        payload = {path: (root / path).read_bytes() for path in paths}
        blank_templates(payload)
        raw = gzip.decompress(payload[paths[0]]).decode()
        data = json.loads(raw[raw.index('{'):])['data']
        self.assertTrue({8, 9} <= {track['program']['type'] for track in data['tracks']})
        self.assertFalse(data['samples'])

    def test_flat_minor_filename_uses_native_key_label(self):
        meta = _parse_bolero_filename('Astro1Deep - 01 Test [Bbm 81BPM 4-4 Mono].wav')
        self.assertEqual(meta['full_key'], 'A# Natural Minor')
