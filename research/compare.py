"""Offline LJ2405D comparison for macOS. No installation, print queues or USB writes."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

BUILD = Path(__file__).resolve().parents[1] / 'build.sh'
PPD = Path('/etc/cups/ppd/Lenovo_LJ2405D.ppd')
FILTER = Path('/Library/Printers/Lenovo/Filter/rastertobrother2300.bundle/Contents/MacOS/rastertobrother2300')
BASELINE = Path(__file__).resolve().with_name('baseline.txt')
MODES = ['None', 'DuplexNoTumble', 'DuplexTumble']


def run(*args, **kw):
    subprocess.run(args, check=True, **kw)


def convert(output, *cmd, **kw):
    with output.open('wb') as out, output.with_suffix('.log').open('ab') as log:
        try:
            run(*cmd, stdout=out, stderr=log, **kw)
        except subprocess.CalledProcessError:
            print(output.with_suffix('.log').read_text(errors='replace')[-1500:], file=sys.stderr)
            raise


def prepare(build, reuse):
    if not reuse:
        run(BUILD, build)
    return {
        'lenovo': (PPD, FILTER),
        'stock': (build / 'stock/brl2300d.ppd', build / 'stock/rastertobrlaser'),
        'trial': (build / 'trial/lj2405d.ppd', build / 'trial/rastertobrlaser'),
    }


def render(decoder, pdf, tag, ppd, binary, mode, count=2, blank_back=False):
    base = pdf.parent / tag
    job = base.with_suffix('.prn')
    with tempfile.TemporaryFile() as raster:
        with base.with_suffix('.log').open('wb') as log:
            run('cupsfilter', '-p', ppd, '-i', 'application/pdf', '-m',
                'application/vnd.cups-raster', '-o', 'PageSize=A4', '-o', f'Duplex={mode}',
                pdf, stdout=raster, stderr=log)
        raster.seek(0)
        convert(job, binary, '1', 'demo', 'demo', '1', f'PageSize=A4 Duplex={mode}',
                stdin=raster, env=dict(os.environ, PPD=str(ppd)))
    data = job.read_bytes()
    header, sep, _ = data.partition(b'\x1b*b1030m')
    duplex = re.findall(rb'\x1b&l([012])S', header)
    if not sep or b'ENTER LANGUAGE = PCL' not in header or len(duplex) != 1:
        raise ValueError(f'Unexpected job header: {job.name}')
    run(decoder, job, base, stderr=subprocess.DEVNULL)
    pages = sorted(pdf.parent.glob(f'{tag}-*.pbm'))
    if len(pages) != count + int(blank_back):
        raise ValueError(f'{tag}: expected {count} pages and {int(blank_back)} blank, got {len(pages)}')
    hashes = []
    for page in pages:
        pbm = page.read_bytes()
        header, pixels = pbm.split(b'\n', 1)
        if blank_back and page == pages[-1]:
            if not header.endswith(b' 6817') or any(pixels):
                raise ValueError(f'Expected a blank A4 back: {page}')
            continue
        if not any(pixels):
            raise ValueError(f'Blank test page: {page}')
        hashes.append(hashlib.sha256(pbm).hexdigest())
    return int(duplex[0]), hashes


def check_trial_scope(root, pair):
    ppd, binary = pair
    original = ppd.read_text()
    for name, old, new in [('model', '/cupsInteger9 2405', ''),
                           ('resolution', 'HWResolution[600 600]', 'HWResolution[300 300]'),
                           ('paper', 'A4', 'Letter')]:
        if old not in original:
            raise ValueError(f'Missing trial PPD setting: {old}')
        wrong = root / f'{name}.ppd'
        data = original.replace(old, new)
        if name == 'paper':
            data = data.replace('595 842', '612 792')
        wrong.write_text(data)
        with tempfile.TemporaryFile() as raster:
            run('cupsfilter', '-p', wrong, '-i', 'application/pdf', '-m',
                'application/vnd.cups-raster', root / 'job-a.pdf',
                stdout=raster, stderr=subprocess.DEVNULL)
            raster.seek(0)
            result = subprocess.run([binary, '1', 'demo', 'demo', '1', ''],
                                    stdin=raster, capture_output=True, env=dict(os.environ, PPD=str(wrong)))
        if result.returncode != 1 or result.stdout or b'Expected LJ2405D' not in result.stderr:
            raise ValueError(f'Trial did not reject {name} mismatch cleanly')


def extended(root, build, drivers, export):
    samples = BUILD.parent / 'output/pdf'
    calibration = {}
    for name, count in [('calibration', 1), ('quality', 2), ('duplex', 3),
                        ('job-a', 1), ('job-b', 1)]:
        pdf = root / f'{name}.pdf'
        shutil.copyfile(samples / pdf.name, pdf)
        for mode in MODES[1:] if name == 'duplex' else MODES[:1]:
            for driver, pair in drivers.items():
                if driver == 'lenovo' and name != 'calibration':
                    continue
                tag = f'{name}-{mode}-{driver}'
                code, hashes = render(build / 'brdecode', pdf, tag, *pair, mode, count,
                                      blank_back=name == 'duplex')
                expected = 2 if driver == 'stock' and mode != 'None' else MODES.index(mode)
                if code != expected or len(set(hashes)) != count:
                    raise ValueError(f'Unexpected command or repeated page in {tag}')
                if name == 'calibration':
                    calibration[driver] = (hashes, root / f'{tag}.prn')
    if 'lenovo' in calibration and calibration['trial'][0] != calibration['lenovo'][0]:
        raise ValueError('Calibration: trial and Lenovo differ')
    check_trial_scope(root, drivers['trial'])
    if export:
        for driver, (_, job) in calibration.items():
            shutil.copyfile(job, export / f'calibration-{driver}.prn')
    print('PASS: calibration, quality, odd duplex, two single jobs and 3 trial guards (offline)')


def compare(root, saved, export, build_dir, variant, extra):
    build = build_dir.resolve() if build_dir else root / 'build'
    drivers = prepare(build, build_dir is not None)
    decoder = build / 'brdecode'
    reference = {}
    if saved:
        del drivers['lenovo']
    for line in BASELINE.read_text().splitlines():
        if line.startswith('PASS:'):
            continue
        sample, mode, driver, command, first, second = line.split()
        reference[sample, mode, driver] = (int(command[2]), [first, second])
    samples = {
        'short': 'FIRST TOP LEFT 1\n\fSECOND TOP LEFT 2\n',
        'dense': '\f'.join('\n'.join(f'P{p} L{i:02} ' + '0123456789 ' * 6
                                    for i in range(63)) for p in (1, 2)),
    }
    for sample, content in samples.items():
        txt = root / f'{sample}.txt'
        pdf = txt.with_suffix('.pdf')
        txt.write_text(content)
        convert(pdf, 'cupsfilter', '-i', 'text/plain', '-m', 'application/pdf',
                '-o', 'PageSize=A4', txt)
        for index, mode in enumerate(MODES):
            jobs = {k: render(decoder, pdf, f'{sample}-{mode}-{k}', *drv, mode)
                    for k, drv in drivers.items()}
            for k, (code, hashes) in jobs.items():
                print(sample, mode, k, f'&l{code}S', *hashes)
            expected = reference[sample, mode, 'lenovo'] if saved else jobs['lenovo']
            if expected[0] != index or expected != jobs['trial']:
                raise ValueError(f'Mismatch for {sample}, {mode}')
            if saved or variant == 'stock':
                if jobs['stock'] != reference[sample, mode, 'stock']:
                    raise ValueError(f'Stock mismatch for {sample}, {mode}')
            if sample == 'short' and mode == 'None':
                first_hash = jobs[variant][1][0]
    print('PASS: 12 decoded page comparisons and 6 duplex mode checks (offline only)')
    if export:
        txt = root / 'single.txt'
        txt.write_text(samples['short'].split('\f')[0])
        pdf = txt.with_suffix('.pdf')
        convert(pdf, 'cupsfilter', '-i', 'text/plain', '-m', 'application/pdf',
                '-o', 'PageSize=A4', txt)
        if render(decoder, pdf, 'single', *drivers[variant], 'None', 1) != (0, [first_hash]):
            raise ValueError('Single-page check failed')
        export.mkdir(mode=0o700)
        for name, source in [('single', 'single'), ('long', f'short-DuplexNoTumble-{variant}'),
                             ('short', f'short-DuplexTumble-{variant}')]:
            (export / f'{name}.prn').write_bytes((root / f'{source}.prn').read_bytes())
        print(f'Three {variant} sample jobs saved to {export}. No jobs sent.')
    if extra:
        extended(root, build, drivers, export)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', action='store_true',
                        help='Use archived hashes instead of running the Intel Lenovo filter')
    exports = parser.add_mutually_exclusive_group()
    exports.add_argument('--export', type=Path, metavar='NEW_DIR',
                        help='Save three verified trial .prn files locally without printing')
    exports.add_argument('--export-stock', type=Path, metavar='NEW_DIR',
                         help='Save three verified upstream .prn files without printing')
    parser.add_argument('--build-dir', type=Path, help='Use a local build.sh output directory')
    parser.add_argument('--extended', action='store_true',
                        help='Check samples.py PDFs and include calibration jobs when exporting')
    args = parser.parse_args()
    if args.build_dir and not (args.build_dir / '.lj2405d-build').is_file():
        parser.error('Expected an output directory created by build.sh')
    export = args.export or args.export_stock
    if export and export.exists():
        parser.error('Export directory must be new')
    if not args.baseline and not (PPD.is_file() and FILTER.is_file()):
        parser.error('Missing Lenovo PPD or filter. Try --baseline.')
    with tempfile.TemporaryDirectory(prefix='lj2405d-') as work:
        compare(Path(work), args.baseline, export, args.build_dir,
                'stock' if args.export_stock else 'trial', args.extended)
