"""Offline LJ2405D comparison for macOS. No installation, print queues or USB writes."""
import argparse
import hashlib
import os
from pathlib import Path
import re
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


def render(decoder, pdf, tag, ppd, binary, mode, count=2):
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
    if len(pages) != count:
        raise ValueError(f'{tag}: expected {count} pages, got {len(pages)}')
    hashes = []
    for page in pages:
        pbm = page.read_bytes()
        if not any(pbm.split(b'\n', 1)[1]):
            raise ValueError(f'Blank test page: {page}')
        hashes.append(hashlib.sha256(pbm).hexdigest())
    return int(duplex[0]), hashes


def compare(root, saved, export, build_dir):
    build = build_dir.resolve() if build_dir else root / 'build'
    drivers = prepare(build, build_dir is not None)
    decoder = build / 'brdecode'
    reference = {}
    if saved:
        del drivers['lenovo']
        for line in BASELINE.read_text().splitlines():
            if ' lenovo ' in line:
                sample, mode, _, command, first, second = line.split()
                reference[sample, mode] = (int(command[2]), [first, second])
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
            expected = reference[sample, mode] if saved else jobs['lenovo']
            if expected[0] != index or expected != jobs['trial']:
                raise ValueError(f'Mismatch for {sample}, {mode}')
            if sample == 'short' and mode == 'None':
                first_hash = expected[1][0]
    print('PASS: 12 decoded page comparisons and 6 duplex mode checks (offline only)')
    if export:
        txt = root / 'single.txt'
        txt.write_text(samples['short'].split('\f')[0])
        pdf = txt.with_suffix('.pdf')
        convert(pdf, 'cupsfilter', '-i', 'text/plain', '-m', 'application/pdf',
                '-o', 'PageSize=A4', txt)
        if render(decoder, pdf, 'single-trial', *drivers['trial'], 'None', 1) != (0, [first_hash]):
            raise ValueError('Single-page check failed')
        export.mkdir(mode=0o700)
        for name, source in [('single', 'single-trial'), ('long', 'short-DuplexNoTumble-trial'),
                             ('short', 'short-DuplexTumble-trial')]:
            (export / f'{name}.prn').write_bytes((root / f'{source}.prn').read_bytes())
        print(f'Three sample jobs saved to {export}. No jobs sent.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', action='store_true',
                        help='Use archived hashes instead of running the Intel Lenovo filter')
    parser.add_argument('--export', type=Path, metavar='NEW_DIR',
                        help='Save three verified trial .prn files locally without printing')
    parser.add_argument('--build-dir', type=Path, help='Use a local build.sh output directory')
    args = parser.parse_args()
    if args.build_dir and not (args.build_dir / '.lj2405d-build').is_file():
        parser.error('Expected an output directory created by build.sh')
    if args.export and args.export.exists():
        parser.error('Export directory must be new')
    if not args.baseline and not (PPD.is_file() and FILTER.is_file()):
        parser.error('Missing Lenovo PPD or filter. Try --baseline.')
    with tempfile.TemporaryDirectory(prefix='lj2405d-') as work:
        compare(Path(work), args.baseline, args.export, args.build_dir)
