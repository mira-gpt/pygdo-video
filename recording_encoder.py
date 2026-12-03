"""Keep FFmpeg tied to Dog's control pipe, including on unexpected Dog exit."""
import os
import select
import subprocess
import sys
from pathlib import Path

if __package__:
    from gdo.base.process_label import labeled_command


ENCODER_NAMES = {
    'recording': ('dog-screen-rec', 'dog-screen-recording'),
    'live': ('dog-live-hls', 'dog-direct-livestream'),
}


def main(command, role=None):
    if not command:
        return 2
    options = dict(stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    names = ENCODER_NAMES.get(role)
    if names and sys.platform.startswith('linux'):
        if __package__:
            command = labeled_command(command, *names)
        else:
            helper = Path(__file__).resolve().parents[1] / 'base' / 'process_label.py'
            command = ['python3', str(helper), *names, *command]
    process = subprocess.Popen(command, **options)
    try:
        while process.poll() is None:
            ready, _, _ = select.select([sys.stdin], [], [], .25)
            if ready:
                data = os.read(sys.stdin.fileno(), 1024)
                if not data or b'q' in data:
                    try:
                        process.stdin.write(b'q\n')
                        process.stdin.flush()
                    except (BrokenPipeError, OSError):
                        pass
                    try:
                        return process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.terminate()
                        try:
                            return process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            return process.wait()
        return process.returncode
    finally:
        if process.stdin:
            process.stdin.close()


if __name__ == '__main__':
    command = sys.argv[1:]
    role = command.pop(0).removeprefix('--role=') if command and command[0].startswith('--role=') else None
    sys.exit(main(command, role))
