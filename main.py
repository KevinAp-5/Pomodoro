#!/usr/bin/env python3

import argparse
import ctypes
import shutil
import sys
import threading
from pathlib import Path
from time import monotonic, sleep

from plyer import notification


DEFAULT_CONFIG = {
    'work': 25,
    'rest': 5,
    'long rest': 15,
}
SOUND_PATH = Path(__file__).resolve().parent / 'sounds' / 'sound.mp3'


def positive_minutes(value):
    try:
        minutes = int(float(value))
    except (ValueError, OverflowError) as error:
        raise argparse.ArgumentTypeError('must be a positive number') from error

    if minutes <= 0:
        raise argparse.ArgumentTypeError('must be greater than zero')
    return minutes


def parse_config():
    parser = argparse.ArgumentParser(description='Run a four-stage Pomodoro clock.')
    parser.add_argument(
        'work',
        nargs='?',
        type=positive_minutes,
        default=DEFAULT_CONFIG['work'],
    )
    parser.add_argument(
        'rest',
        nargs='?',
        type=positive_minutes,
        default=DEFAULT_CONFIG['rest'],
    )
    parser.add_argument(
        'long_rest',
        nargs='?',
        type=positive_minutes,
        default=DEFAULT_CONFIG['long rest'],
    )
    args = parser.parse_args()
    return {
        'work': args.work,
        'rest': args.rest,
        'long rest': args.long_rest,
    }


def make_clock(seconds):
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 60 * 60)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f'{hours:02}:{minutes:02}:{seconds:02}'
    return f'{minutes:02}:{seconds:02}'


def terminal_size():
    return min(shutil.get_terminal_size((80, 24)).columns, 100)


def banner(title):
    size = terminal_size()
    line = '=' * size
    return f'{line}\n{title.title().center(size)}\n{line}'


def format_config(config):
    return ' | '.join(
        f'{title.title()}: {make_clock(minutes * 60)}'
        for title, minutes in config.items()
    )


def show_config(config):
    print(format_config(config))
    print()


def print_clock(seconds):
    clock = make_clock(seconds)
    print(f'\r{clock.center(terminal_size())}', flush=True, end='')


def print_line():
    print('-' * int(terminal_size() * 0.75))


class Keyboard:
    def treat_input(self):
        while True:
            try:
                answer = input('\nDo you want to continue? [Y/n]\n>>> ').strip().lower()
            except (EOFError, KeyboardInterrupt):
                print('\nBye!')
                raise SystemExit(0)

            if not answer:
                continue

            choice = answer[0]
            if choice == 'y':
                print('Continuing.')
                return 'continue'
            if choice == 'n':
                print('\nBye!')
                raise SystemExit(0)
            if choice == 'k':
                print('Killed.')
                return 'kill'
            if choice == 'r':
                print('Restarted.')
                return 'restart'
            if choice == 'g':
                return self.get_time()

            print('Invalid answer! Use Y, N, K, R or G.')

    def get_time(self):
        while True:
            try:
                value = input('What time you stopped at:\n>>> ').strip()
                if ':' in value:
                    parts = value.split(':')
                    if len(parts) != 2:
                        raise ValueError
                    minutes, seconds = (int(part) for part in parts)
                    if minutes < 0 or seconds < 0 or seconds >= 60:
                        raise ValueError
                    return minutes * 60 + seconds
                return int(value) * 60
            except (ValueError, OverflowError):
                print('Invalid time. Use seconds or MM:SS.')


def time_counter(title, minutes):
    seconds = minutes * 60
    while seconds > 0:
        print_clock(seconds)
        try:
            sleep(1)
        except KeyboardInterrupt:
            action = Keyboard().treat_input()
            if action == 'kill':
                return 'kill'
            if action == 'restart':
                return 'restart'
            if isinstance(action, int):
                seconds = action
            print(f'\n{banner(title)}')
            continue
        seconds -= 1
    return None


def run_configs(config):
    items = list(config.items())
    for index, (title, minutes) in enumerate(items):
        print(banner(title))
        while time_counter(title, minutes) == 'restart':
            pass

        print()
        if title == 'long rest':
            send_notification(
                title='Pomodoro cycle is done!',
                message='Congratulations',
            )
        else:
            next_minutes = items[(index + 1) % len(items)][1]
            send_notification(
                title=f'{title.title()} is done!',
                message=f'{next_minutes}:00 minutes is about to run.',
            )
        print(f'{title.title()} is done!')


def mci_error(error_code):
    error_buffer = ctypes.create_unicode_buffer(256)
    success = ctypes.windll.winmm.mciGetErrorStringW(
        error_code,
        error_buffer,
        len(error_buffer),
    )
    if success:
        return error_buffer.value
    return f'MCI error code {error_code}'


def mci_command(command):
    result = ctypes.windll.winmm.mciSendStringW(command, None, 0, None)
    if result:
        raise OSError(mci_error(result))


def play_bell():
    if sys.platform != 'win32':
        raise OSError('Bell playback is available only on Windows')

    mci_command(
        f'open "{SOUND_PATH}" type mpegvideo alias pomodoro_bell'
    )
    try:
        mci_command('play pomodoro_bell wait')
    finally:
        mci_command('close pomodoro_bell')


def play_bell_safely():
    try:
        play_bell()
    except OSError as error:
        print(f'\nCould not play bell: {error}', file=sys.stderr)


def send_notification(title, message, timeout=6):
    threading.Thread(target=play_bell_safely, daemon=True).start()
    notification.notify(
        title=title,
        message=message,
        timeout=timeout,
        app_name='Pomodoro',
    )


def calculate_total_time(config):
    work = config['work'] * 4
    rest = config['rest'] * 3 + config['long rest']
    return {
        'Worked': work,
        'Rested': rest,
        'Total time': work + rest,
    }


def format_time(title, clock):
    print(f'{title:<12} -> {clock:>10}')


def show_time(total_time):
    for title, minutes in total_time.items():
        format_time(title, make_clock(minutes * 60))


def start(config):
    print(banner('Pomodoro Clock'))
    print(format_config(config).center(terminal_size()))
    print('-' * int(terminal_size() * 0.60))


def run_clocks(config):
    for stage in range(1, 5):
        if stage == 4:
            stage_config = {
                'work': config['work'],
                'long rest': config['long rest'],
            }
            print(f'Stage {stage} - Final')
        else:
            stage_config = {
                'work': config['work'],
                'rest': config['rest'],
            }
            print(f'Stage {stage}')

        show_config(stage_config)
        run_configs(stage_config)
        print_line()


def main():
    started_at = monotonic()
    config = parse_config()
    start(config)
    run_clocks(config)
    show_time(calculate_total_time(config))
    format_time('Elapsed', make_clock(int(monotonic() - started_at)))
    print('\nPomodoro is done!')


if __name__ == '__main__':
    main()
