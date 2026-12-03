"""Build a source-only BeatOS distribution from an explicit allowlist."""
import argparse
import sys
sys.dont_write_bytecode = True
import hashlib
import gzip
import json
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET
from index_mpc_library import render_catalog
from beatos_paths import entry_html, ENTRY_NAMES, CATALOG_REL


FILES = ('serve_mpc.py', 'hardware_kit_builder.py', 'mpc_compat.py', 'po_backup_protocols.py', 'vendor/po33_decode.py', 'vendor/po33_verify.py', 'vendor/PO33_DECODER_LICENSE.txt', 'index_mpc_library.py', 'beatos_paths.py', 'beatos_i18n.py', 'beatos_runtime.py',
         'installer.py', 'install.sh', 'requirements-beatos.txt', 'schema.sql', 'LICENSE', 'LICENSE.md',
         'README.md', 'README_ES.md', 'language_config.json', 'GUIA_INSTALACION.md', 'GUIA_INSTALACION_EN.md', 'build_release.py',
         'templates/catalogo.html', 'docs/assets/po33-capture-worklet.js', 'docs/assets/beatos-maintenance.js', 'docs/MASTER_ECOSISTEMA_DISCOS.html', 'templates/template_drum.xpm',
         'templates/template_project.xpj', 'tests/test_hardware_kit_builder.py',
         'tests/test_po_backup_protocols.py', 'tests/test_serve_mpc.py', 'tests/test_indexer.py', 'tests/test_metadata.py', 'tests/test_installer.py', 'tests/test_mute_groups.py',
         'tests/test_pad_audio.cjs', 'tests/test_library_ui.cjs', 'tests/test_creator_identity.cjs', 'tests/test_po33_backups.cjs', 'tests/test_i18n.cjs', 'tests/test_installer_language.py', 'tests/test_index_language.py', 'tests/test_server_language.py', 'tests/test_target_bank_load.cjs', 'tests/test_documentation_links.py', 'tests/smoke_browser_i18n.py', 'ABRIR_BEATOS.command', 'ABRIR_BEATOS.bat', 'tests/test_hub_workflows.py', 'tests/test_runtime_bootstrap.py', 'scripts/cerebro_faiss_engine.py', 'docs/assets/hardware/sources.json')
VERSION = Path(__file__).with_name('VERSION').read_text(encoding='utf-8').strip()


def blank_templates(payload):
    from mpc_compat import restore_mixer_tracks, reconcile_generated_clips

    root = ET.fromstring(payload['templates/template_drum.xpm'])
    for element in root.iter():
        if element.tag in {'SampleName', 'SampleFile'}:
            element.text = ''
        elif element.tag == 'MuteGroup' or element.tag.startswith('MuteTarget'):
            element.text = '0'
        elif element.tag == 'Active':
            element.text = 'False'
        elif element.tag == 'ProgramName':
            element.text = 'BeatOS_Template'
    payload['templates/template_drum.xpm'] = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    raw = gzip.decompress(payload['templates/template_project.xpj']).decode('utf-8')
    start = raw.index('{')
    project = json.loads(raw[start:])

    def clean(value):
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if key in {'samples', 'events', 'songs'} and isinstance(item, list):
                    result[key] = []
                elif key == 'whichMuteGroup':
                    result[key] = 0
                elif key == 'muteTargets' and isinstance(item, dict):
                    result[key] = {k: 0 for k in item}
                elif key in {'sampleName', 'sampleFile'}:
                    result[key] = ''
                elif key == 'active' and ('sampleName' in value or 'sampleFile' in value):
                    result[key] = False
                else:
                    result[key] = clean(item)
            return result
        if isinstance(value, list):
            return [clean(item) for item in value]
        if isinstance(value, str):
            if value.startswith(('/Users/', '/Volumes/')) or value.lower().endswith(('.wav', '.aif', '.aiff', '.mp3')):
                return ''
            return value.replace('Astro1Deep_Kit_01', 'BeatOS_Template')
        return value

    project = clean(project)
    project['data']['tracks'] = project['data'].get('tracks', [])[:1]
    restore_mixer_tracks(project['data'])
    reconcile_generated_clips(project['data'])
    text = raw[:start] + json.dumps(project, ensure_ascii=False)
    assert not project['data'].get('samples') and '/Users/' not in text and '/Volumes/' not in text
    payload['templates/template_project.xpj'] = gzip.compress(text.encode(), mtime=0)


def build_release(destination):
    source = Path(__file__).resolve().parent
    payload = {name: (source / name).read_bytes() for name in FILES}
    documentation = [p for p in (source / 'docs').rglob('*.md') if p.is_file() and not p.is_symlink()]
    references = payload['templates/catalogo.html'].decode() + '\n' + '\n'.join(p.read_text(encoding='utf-8') for p in documentation)
    for path in (source / 'docs').rglob('*'):
        if path.is_file() and not path.name.startswith('.') and not path.is_symlink() and (path.suffix.lower() in {'.md', '.svg', '.jpg', '.png', '.webp'} or path.relative_to(source).as_posix() in {'docs/index.html', 'docs/index-es.html', 'docs/sitemap.xml', 'docs/robots.txt', 'docs/llms.txt'}):
            if 'branding' in path.parts and 'creator' not in path.parts and path.stem not in references:
                continue
            payload[path.relative_to(source).as_posix()] = path.read_bytes()
    empty_catalog = render_catalog(payload['templates/catalogo.html'].decode(), [], {}).encode()
    blank_templates(payload)
    payload = {'BeatOS/' + name: data for name, data in payload.items()}
    payload[CATALOG_REL] = empty_catalog
    payload.update({name: entry_html(name).encode() for name in ENTRY_NAMES})
    payload['BeatOS/VERSION'] = (VERSION + '\n').encode()
    manifest = {name: hashlib.sha256(data).hexdigest() for name, data in sorted(payload.items())}
    payload['BeatOS/MANIFEST.sha256.json'] = (json.dumps(manifest, indent=2) + '\n').encode()
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix('.zip.new')
    with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(payload.items()):
            info = zipfile.ZipInfo(f'BeatOS-{VERSION}/{name}')
            info.external_attr = (0o100755 if name.endswith(('.sh', '.command')) else 0o100644) << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(temporary) as archive:
        assert archive.testzip() is None
        assert all(hashlib.sha256(archive.read(f'BeatOS-{VERSION}/{name}')).hexdigest() == digest
                   for name, digest in manifest.items())
    temporary.replace(destination)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    print(build_release(parser.parse_args().destination))
