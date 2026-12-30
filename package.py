import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
BUILD = ROOT / 'build'


def build():
    temporary = BUILD / 'tmp'
    temporary.mkdir(parents=True, exist_ok=True)
    os.environ['TMP'] = os.environ['TEMP'] = str(temporary)
    os.environ['PYINSTALLER_CONFIG_DIR'] = str(BUILD / 'cache')
    (ROOT / 'dist').mkdir(exist_ok=True)
    compiler = BUILD / 'nsis-3.13' / 'makensis.exe'
    if not compiler.is_file():
        raise SystemExit('Missing compiler: ' + str(compiler))
    subprocess.run([
        sys.executable, '-B', '-m', 'PyInstaller', '--noconfirm', '--windowed', '--onedir',
        '--name', 'Shizhou', '--icon', ROOT / 'shizhou.ico', '--hidden-import', 'win32crypt',
        '--specpath', BUILD, '--workpath', BUILD / 'pyinstaller-work', '--distpath', BUILD / 'dist',
        '--paths', ROOT, ROOT / 'start.pyw'
    ], check=True)
    payload = BUILD / 'dist' / 'Shizhou'
    entries = sorted(payload.rglob('*'), key=lambda path: len(path.parts), reverse=True)
    commands = []
    for entry in entries:
        if entry.suffix.lower() in {'.sqlite3', '.db', '.md', '.log'} or entry.name == 'settings.json':
            raise ValueError('Unexpected user file: ' + str(entry))
        action = 'RMDir' if entry.is_dir() else 'Delete'
        commands.append(f'{action} "$INSTDIR\\{entry.relative_to(payload)}"')
    (BUILD / 'uninstall-files.nsh').write_text('\n'.join(commands) + '\n', encoding='utf-8-sig')
    subprocess.run([compiler, '/INPUTCHARSET', 'UTF8', ROOT / 'installer.nsi'], check=True)


if __name__ == '__main__':
    build()
