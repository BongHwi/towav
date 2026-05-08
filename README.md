# ToWav

ToWav is a small single-file audio trim and conversion app backed by `ffmpeg`.
It can open common audio files and audio tracks from MOV files, preview the waveform, trim the selected range, and export the result as WAV or M4A.

## Requirements

- Python 3.10 or newer
- `ffmpeg` and `ffprobe`
- Python dependencies from `requirements.txt`

On macOS, the easiest way to install `ffmpeg` is Homebrew:

```sh
brew install ffmpeg
```

On Windows, install `ffmpeg` separately and add it to `PATH`, or bundle `ffmpeg.exe` and `ffprobe.exe` when building the portable app.

Install the Python dependencies:

```sh
python3 -m pip install -r requirements.txt
```

## Run the GUI

```sh
python3 -m towav.gui
```

Open one audio or MOV file, drag the left and right trim handles on the waveform, preview the selected region, apply trims, undo with `Ctrl+Z`, and export to WAV or M4A.

## macOS App Wrapper

This repo includes a lightweight source-tree `ToWav.app` wrapper for local use. It is not a signed release build; it launches the project with a local Python environment that has PySide6 installed.

After installing the requirements, link the wrapper into Applications so Spotlight can find it:

```sh
ln -sfn "$PWD/ToWav.app" "$HOME/Applications/ToWav.app"
open "$HOME/Applications/ToWav.app"
```

The wrapper expects `ffmpeg` / `ffprobe` to be available from Homebrew or `PATH`.

## Windows Portable EXE

Build on Windows from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File tools/build_windows.ps1
```

The output is `dist\ToWav\ToWav.exe`. Zip the whole `dist\ToWav` folder for a portable build.

If you want ffmpeg bundled, place `ffmpeg.exe`, `ffprobe.exe`, and optionally `ffplay.exe` in `vendor\ffmpeg\bin` before running the build script. Otherwise, ToWav will use ffmpeg from `PATH`.

`vendor\ffmpeg` is intentionally ignored by git so release builds do not accidentally commit large ffmpeg binaries.

## CLI

```sh
python3 -m towav.cli input.mp3 --format wav --start 0:10 --end 0:42
python3 -m towav.cli one.mp3 two.m4a --format m4a
python3 -m towav.cli clip.mov --format wav
```

## Tests

```sh
python3 -m unittest discover -s tests
```

## License

MIT
