#!/usr/bin/python3 -B
"""Exercise generated launchers with the real xdg-utils and inert executables."""
import os
from pathlib import Path
import runpy
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

installer = Path(__file__).resolve().parents[1] / 'scripts/install-app-scale.py'
with TemporaryDirectory(prefix='xdg-browser-') as directory:
    home = Path(directory)
    config = home / '.config'
    data = home / '.local/share'
    config.mkdir()
    env = dict(HOME=directory, XDG_CURRENT_DESKTOP='dwm', XDG_SESSION_TYPE='x11',
               XDG_CONFIG_HOME=str(config), XDG_DATA_HOME=str(data),
               XDG_CONFIG_DIRS=str(home/'etc'), XDG_DATA_DIRS=str(home/'share'),
               PATH='/usr/bin:/bin', LC_ALL='C.UTF-8', DISPLAY=':9999', XAUTHORITY='/dev/null')
    with patch.dict(os.environ, env, clear=True):
        install = runpy.run_path(str(installer))
    commands = install['commands']
    commands.mkdir(parents=True)
    default = ['[Default Applications]']
    for name, program, types in (
        ('google-chrome', 'google-chrome-stable', ['text/html', 'x-scheme-handler/http', 'x-scheme-handler/https']),
        ('chatgpt', 'chatgpt', ['x-scheme-handler/codex']),
    ):
        exe = commands / program
        exe.write_text('#!/bin/sh\nprintf "%s\\n" "$0" "$@" > "$HOME/invoked"\n')
        exe.chmod(0o755)
        src = home / (name + '.desktop')
        src.write_text(f'[Desktop Entry]\nName={name}\nType=Application\nExec={program} %U\n'
                       f'MimeType={";".join(types)};\n[Desktop Action other]\nExec={program} --other\n')
        for _ in range(2):
            install['desktop'](src, {program})
        default.extend(f'{mime}={src.name}' for mime in types)
        generated = (install['applications'] / src.name).read_text()
        assert f'Exec={exe} %U\n' in generated, 'xdg-utils needs a plain executable path'
        assert generated.count('--other') == 1 and generated.count('%U') == 1
    (config/'mimeapps.list').write_text('\n'.join(default)+'\n')

    def check(*args):
        return subprocess.check_output(args, env=env, text=True, timeout=5).strip()

    for line in default[1:]:
        mime, expected = line.split('=')
        actual = check('xdg-mime', 'query', 'default', mime)
        assert actual == expected, (mime, actual, expected)
    assert check('xdg-settings', 'check', 'default-web-browser', 'google-chrome.desktop') == 'yes'
    # No graphical or system browser fallback if a generated entry is broken.
    env['BROWSER'] = '/bin/false'
    for scheme, program in [('http', 'google-chrome-stable'), ('https', 'google-chrome-stable'),
                            ('codex', 'chatgpt')]:
        url = f'{scheme}://example.invalid/test?a=1&b=2'
        check('xdg-open', url)
        assert (home/'invoked').read_text().splitlines() == [str(commands/program), url]
    with patch.dict(os.environ, HOME=str(home / 'with spaces')):
        other = runpy.run_path(str(installer))
    other['desktop'](home/'google-chrome.desktop', {'google-chrome-stable'})
    spaced = (other['applications'] / 'google-chrome.desktop').read_text()
    assert f'Exec="{other["commands"]}/google-chrome-stable" %U' in spaced
    print('PASS: XDG browser defaults, desktop actions and URI handlers')
