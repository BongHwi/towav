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

This repo includes a lightweight `ToWav.app` wrapper. It is linked into `~/Applications/ToWav.app`, so it can be launched from Spotlight by searching for `ToWav`.

## CLI

```sh
python3 -m towav.cli input.mp3 --format wav --start 0:10 --end 0:42
python3 -m towav.cli one.mp3 two.m4a --format m4a
python3 -m towav.cli clip.mov --format wav
```
