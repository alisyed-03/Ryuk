# Ryuk user guide

## Contents

1. [Downloading a video or song](#downloading-a-video-or-song)
2. [Formats and quality](#formats-and-quality)
3. [Making a GIF](#making-a-gif)
4. [Playlists and channels](#playlists-and-channels)
5. [Subtitles](#subtitles)
6. [The Downloads page](#the-downloads-page)
7. [History](#history)
8. [Settings](#settings)
9. [Keeping Ryuk working: Components and updates](#keeping-ryuk-working-components-and-updates)
10. [Keyboard shortcuts](#keyboard-shortcuts)
11. [Troubleshooting](#troubleshooting)
12. [Where Ryuk keeps its files](#where-ryuk-keeps-its-files)

## Downloading a video or song

1. Copy the link to the page that shows the video or song.
2. In Ryuk, press **Paste**, or click the link field and paste with **Ctrl+V** and then press **Enter**. You can also
   drag a link from your browser onto the Ryuk window.
3. Ryuk shows the title, channel, length and thumbnail. If the site isn't supported, it tells you so.
4. Choose your options (below) and press **Download**.

If clipboard detection is on, Ryuk shows a banner when you copy a link. Click **Use link** to fetch it, or dismiss it.
Ryuk never downloads anything unless you ask it to.

## Formats and quality

| Type | Formats | Notes |
|------|---------|-------|
| Video | MP4, MKV, WebM | MP4 plays almost everywhere. MKV accepts every codec without converting. WebM is the open format. |
| Audio | MP3, M4A, Opus, WAV, FLAC, Original | *Original* keeps the site's audio exactly as it is, with no conversion. |

**Quality** lists only the resolutions the video actually offers, plus **Best available**. If you choose a size the
video doesn't have, Ryuk picks the nearest smaller one. The bitrate used for MP3, M4A and Opus is set in **Settings**.

Most high-quality videos store picture and sound separately, and Ryuk joins them with FFmpeg. FFmpeg comes with the
Windows app. Without it, Ryuk can only download files that already contain both, which may be lower quality.

## Making a GIF

Tick **Also create a GIF**. After the download Ryuk turns the video into a GIF next to it, on your computer with
FFmpeg. Nothing is uploaded. The GIF is optimised for size (15 fps, up to 480 px wide) with a colour palette made for
that clip.

GIFs are at most **10 seconds** long. Videos that short are converted whole. For a longer video, a **GIF from … to …**
row appears: pick the start and end time of the part you want. Changing the start keeps the clip's length; the
clip can't be longer than 10 seconds, and Ryuk adjusts the other time if you go over.

## Playlists and channels

When a link points to a playlist (or a channel's video list), Ryuk shows how many items it has. Press
**Choose items…** to tick the ones you want. Use the filter box and **Select all** / **Select none** to pick quickly. Each item is
added to the queue as its own download, saved in a folder named after the playlist and numbered in playlist order
(`001 - First video.mp4`, …).

## Subtitles

If a video has subtitles, the **Subtitles** menu lists the languages. Choose one, then choose whether to embed it in
the video (MP4/MKV/WebM) or save it as a separate file next to it.

## The Downloads page

Every download gets a card showing its progress, speed, size and time left. Items wait in the queue until a slot is
free; the number of simultaneous downloads is set in **Settings**.

- **✕** cancels a download. The partial file is kept.
- **↻ Retry** restarts a failed or cancelled download and **resumes from where it stopped**.
- The folder button opens the finished file's folder.
- **Cancel all** and **Clear finished** act on the whole list.

The sidebar badge shows how many downloads are running or waiting. If Ryuk isn't the active window, its taskbar entry
flashes when a download finishes.

## History

The History page lists past downloads, newest first. Search by title, site or link. For each item you can open the
file, show it in its folder (when it still exists), copy the link, download it again, or remove it from history.
Removing an entry never deletes the downloaded file.

## Settings

| Setting | What it does |
|---------|--------------|
| Theme | Dark or light. |
| Default folder | Where downloads are saved unless you choose another folder on the Home page. |
| Simultaneous downloads | 1–10 downloads at the same time. |
| Audio quality | Bitrate for MP3, M4A and Opus. |
| Clipboard | Offer links you copy. |
| Metadata / Cover art | Write the title, artist and chapters into the file, and embed the thumbnail as cover art. |
| Updates | Check for a newer yt-dlp when Ryuk starts. |
| Speed limit | Caps each download's speed. |
| Proxy | e.g. `socks5://127.0.0.1:1080` or `http://proxy:8080`. |
| Use sign-in from browser | Uses your browser's cookies when a site requires you to be signed in (for example members-only videos you can already watch). Cookies are read only when needed and never stored by Ryuk. |

## Keeping Ryuk working: Components and updates

Websites change often, and when one does, yt-dlp (the engine Ryuk uses) gets an update. **Settings → Components**
shows the versions in use:

- **yt-dlp**: press **Check for updates** and then **Update to …**. The new version is downloaded from PyPI and checked,
  then used the next time Ryuk starts (Ryuk offers to restart). If an update ever fails to load, Ryuk automatically
  goes back to the version it was installed with.
- **FFmpeg** and **Deno**: shows where each was found. If one is missing or broken, press **Install** (or **Reinstall**) to download a
  checked copy into Ryuk's own folder. This needs no admin rights and works on Windows, macOS and Linux, on both
  Intel/AMD and ARM computers.

## Keyboard shortcuts

| Keys | Action |
|------|--------|
| Ctrl+L | Focus the link field |
| Ctrl+Shift+V | Paste a link and fetch it |
| Enter | Fetch the link in the link field |
| Ctrl+Enter | Start the download |
| Ctrl+O | Open the download folder |
| Ctrl+F | Search history |
| Ctrl+1 … Ctrl+4 | Home, Downloads, History, Settings |
| Ctrl+, | Settings |
| F1 | Show the shortcut list |

On macOS, use ⌘ instead of Ctrl.

## Troubleshooting

| Message | What to do |
|---------|------------|
| *This site isn't supported* | Ryuk works with the sites yt-dlp supports (see Settings → About → Supported sites). Check that you copied the page link, not a link to a search or home page. |
| *DRM-protected* | Paid streaming services encrypt their media. Ryuk doesn't remove DRM, so these can't be downloaded. |
| *Sign-in required* / *members-only* | Set **Use sign-in from browser** to the browser where you're signed in, then try again. |
| *Not available in your country* | The site blocks your region. A proxy you're allowed to use may help. |
| *Couldn't reach the website* | Check your connection, proxy and firewall. |
| *FFmpeg is missing* | Install it from **Settings → Components**. |
| *FFmpeg is installed but couldn't be started* | Security software is usually blocking it. On Windows, check **Windows Security → Protection history** and allow `ffmpeg.exe`. On macOS, run `xattr -dr com.apple.quarantine /Applications/Ryuk.app` in Terminal. Ryuk also tries an FFmpeg installed from **Settings → Components**. |
| macOS: *Ryuk can't be opened* | Click **Done**, then **System Settings → Privacy & Security → Open Anyway**. |
| Linux: the AppImage won't start | Run it with `--appimage-extract-and-run`, install the `fuse` package, or use the `.deb`. |
| A site that used to work fails | Update yt-dlp from Settings → Components. |

Logs help with bug reports: **Settings → About → Open log folder**. Start Ryuk with `--debug` for more detail.

## Where Ryuk keeps its files

Ryuk uses the standard per-user folders for your operating system:

| | Windows | macOS | Linux |
|-|---------|-------|-------|
| Settings | `%LOCALAPPDATA%\Ryuk` | `~/Library/Application Support/Ryuk` | `~/.config/Ryuk` |
| History, yt-dlp updates, tools | `%LOCALAPPDATA%\Ryuk` | `~/Library/Application Support/Ryuk` | `~/.local/share/Ryuk` |
| Logs | `%LOCALAPPDATA%\Ryuk\Logs` | `~/Library/Logs/Ryuk` | `~/.local/state/Ryuk/log` |

Set the `RYUK_HOME` environment variable to keep everything in one folder instead (handy for a portable setup).
