# ToWav

Single-file audio trim and conversion GUI for WAV and M4A, backed by `ffmpeg`. Audio tracks from MOV files are supported as inputs.

## Setup

Install `ffmpeg` and Python dependencies:

```sh
brew install ffmpeg
python3 -m pip install -r requirements.txt
```

## GUI

```sh
python3 -m towav.gui
```

Open one audio or MOV file, drag the left and right trim handles on the waveform, preview the selected region, apply trims, undo with `Ctrl+Z`, and export to WAV or M4A.

## macOS App

This repo includes a lightweight `ToWav.app` wrapper for local use. After installing the setup requirements above, link it into Applications so Spotlight can find it:

```sh
ln -sfn "$PWD/ToWav.app" "$HOME/Applications/ToWav.app"
open "$HOME/Applications/ToWav.app"
```

The wrapper launches the project with your local Python and expects `ffmpeg` / `ffprobe` to be available from Homebrew or `PATH`.

## Windows Portable EXE

Build on Windows with:

```powershell
powershell -ExecutionPolicy Bypass -File tools/build_windows.ps1
```

The output is `dist\ToWav\ToWav.exe`. Zip the whole `dist\ToWav` folder for a portable build.

If you want ffmpeg bundled, place `ffmpeg.exe`, `ffprobe.exe`, and optionally `ffplay.exe` in `vendor\ffmpeg\bin` before running the build script. Otherwise, ToWav will use ffmpeg from `PATH`.

`vendor\ffmpeg` is intentionally ignored by git so release builds do not accidentally commit large ffmpeg binaries.

## Publishing to GitHub

After creating an empty GitHub repository:

```sh
git remote add origin git@github.com:<your-user>/<your-repo>.git
git branch -M main
git push -u origin main
```

## CLI

```sh
python3 -m towav.cli input.mp3 --format wav --start 0:10 --end 0:42
python3 -m towav.cli one.mp3 two.m4a --format m4a
python3 -m towav.cli clip.mov --format wav
```
