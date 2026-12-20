# Cardchive

An archive.org live-music browser and player for the M5Stack CardputerZero. It
streams recordings from the Internet Archive's
[Live Music Archive](https://archive.org/details/etree) for **any artist** and
picks the best available recording of each show.

Audio is streamed by [`mpv`](https://mpv.io), and the UI is a small pygame app
laid out for the CardputerZero's 320×170 screen. It also runs in a desktop
window on macOS and Linux. It is a generalization of Deadputer, which was
hard-wired to the Grateful Dead.

## Browsing

Dates are a poor way to find music you don't know yet, so Cardchive starts from
the artist and offers several ways in:

1. **Home:** type a name and press `Enter`. Saved and recently opened artists
   are listed under the box, followed by **Discover artists** for when you
   have no name in mind:
   - **Popular artists**: the artists behind the most-downloaded recordings
   - **Random artist**: jumps straight to one of those artists
   - **Browse A-Z**: pick a letter (or `#` for names starting with a digit)
2. **Artist menu:**
   - **Top rated**: the artist's best-reviewed shows
   - **Random show**: starts a good show at once
   - **On this day**: shows from today's month and day, across all years
   - **Browse by year** (or **All shows** for small artists)
   - **Venues**: busiest venues first
   - **Find…**: type to filter by date, venue or city
3. **Years and months are adaptive.** An artist with 30 shows or fewer gets one
   flat list. A year with 40 shows or fewer skips the month screen.

Each show row shows its recording type (**SBD** soundboard, **MTX** matrix,
**AUD** audience) and rating.

## Controls

The CardputerZero keyboard has no arrow keys, so its fn-layer arrows
(`;` `.` `,` `/`) are bound alongside the normal arrows. Outside text fields the
letters `F` `X` `Z` `C` also work as up / down / left / right.

**Text fields (Home, Find):** letters, digits and space type. Only `;` `.` (up,
down), the arrow keys, `Enter`, `Backspace` (erase) and `Esc` (back) keep their
meaning, so `Q` and the other hotkeys type normally.

**Everywhere else**

| Key | Action |
| --- | --- |
| `↑` `↓` or `;` `.` (or `F` `X`) | Move in lists. `Page Up` / `Page Down` jump a page |
| `Enter` | Open the item, or play the selected track |
| `Backspace` / `Esc` | Back; `Esc` on Home quits |
| `A` | Artist menu: save or remove the artist |
| `Tab` | Jump to Now Playing while something is playing |
| `Q` | Quit |
| `R` | Track list: cycle through the show's other recordings |

**Now Playing**

| Key | Action |
| --- | --- |
| `6`, `Space` or `Enter` | Pause / resume |
| `5` / `7`, `←` `→` or `,` `/` (or `Z` `C`) | Seek −10s / +10s |
| `8` / `4` or `E` / `W` | Next / previous track |
| `D` `=` `+` or `↑` `;` `F` | Volume up |
| `S` `-` or `↓` `.` `X` | Volume down |
| `B` | Bass boost on / off |

## Run on a desktop

Requires Python 3.9+ and [mpv](https://mpv.io).

```sh
brew install mpv                       # macOS (Debian: apt install mpv libsdl2-2.0-0)
python3 -m venv .venv && .venv/bin/pip install .
.venv/bin/python -m cardchive                 # desktop window, 4x scale
.venv/bin/python -m cardchive --fullscreen    # fill the display
```

## Install on the CardputerZero

```sh
scripts/build-deb.sh            # -> dist/cardchive_0.1.0-1_arm64.deb
scp dist/cardchive_*_arm64.deb pi@<device-ip>:/tmp/
ssh pi@<device-ip> "sudo apt install -y /tmp/cardchive_*_arm64.deb"
```

Use `apt install`, not `dpkg -i`, so the dependencies are installed too. If the
app doesn't appear on the home screen, reboot the device. If it opens and
closes at once, check `/tmp/cardchive-<uid>.log`.

## How the best recording is chosen

Recordings are grouped by date and ranked: junk (DTS, tuning, outtakes) is
penalized, then soundboard > matrix > unknown > audience, then rating (only
counted with at least 3 reviews), then review count. Press `R` on a track list
to try another recording.

Artist listings are cached in `~/.cache/cardchive` for 7 days; saved and recent
artists never expire. Audio is never cached.

## Known limits

- Only the `etree` live-music collection is searched, so studio albums and
  other archive.org audio are not found.
- Artists are matched by the exact `creator` name, so spelling variants
  ("Grateful Dead" vs "The Grateful Dead") are separate artists.
- Popular artists and A-Z lists come from a sample of the 1,000 most-downloaded
  matching recordings, so lesser-known artists can be missing from them (search
  by name still finds them).
- Artist search ranks names by a sample of the most-downloaded matches, so the
  list is approximate and shows no counts. Some artists are not in this
  collection at all (a search for "Phish" finds tribute acts only).
- At most 15,000 recordings per artist are loaded.
- Recordings archive.org files with no date are left out, and recordings are
  streamed as the archive's `VBR MP3` derivatives.

## Disclaimer and license

An unofficial hobby project, not affiliated with the Internet Archive or
M5Stack. It stores no audio: it streams recordings from the Internet Archive
under whatever terms the Archive and its uploaders set. MIT licensed.
