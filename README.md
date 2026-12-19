# Desktop Gus

<img src="animated/story.gif" width="420" alt="Gus drops in, crashes, puts his disk back, waves, dances, sits down and walks off">

Gus is a 125-pixel old-school computer who lives on your Windows desktop, in the spirit of the old
`sheep.exe`. He has a screen for a face, two stubby feet, and a floppy disk that pops out when he
lands too hard.

He walks along your taskbar and across the tops of your open windows, waves when you click him,
dances, sits down, takes naps, and can be picked up and thrown. There is no installer, he never
touches the internet, and he writes nothing to disk.

Double-click `build.cmd`, or run it:

```cmd
build.cmd
```

That drops `Gus.exe` right next to it. Double-click that. There is nothing to install and nothing to
configure. Run it twice if you want two of him.

## Controls

| Do this | Action |
| --- | --- |
| Left-click Gus | Waves at you |
| Click again while he waves | He dances |
| Drag Gus with the mouse | Pick him up |
| Let go while moving | Throw him (mind the physics) |
| Right-click Gus | Open the menu |
| Tray icon next to the clock | Same menu, no Gus required |
| Choose **Goodbye** in the menu | Quit |

The menu offers **Wave**, **Dance**, **Sit down**, **Take a nap**, **Drop in from the top**, and **Goodbye**.

## How it behaves

- Walks on the taskbar and on top of open windows, but not on maximised ones.
- Hides himself while a full-screen game or video is in front, so he never gets in the way.
- Sits on the edge of the taskbar or a window, with his legs hanging over it.
- Rides along when you move the window he is on. Pull it away fast and he falls off.
- Notices other Guses. Run him twice and they stop when they meet, then wave, dance, or shove each
  other. A shove can knock one off a window, into the next Gus, or into shoving back.
- Real gravity. Throw him and he falls, lands, and occasionally crashes.
- Drops in from the top of the screen when he starts.
- No files, no registry keys, no settings, no network calls. Close him and he is gone.

## Building from source

### What you need

Nothing, on Windows 10 or 11.

This is a classic **.NET Framework** (CLR v4) program, not a modern .NET project. There is no
`.csproj`, no `global.json`, no `dotnet build`, no MSBuild, no NuGet and no Visual Studio involved.
`build.cmd` calls the C# compiler that already ships with Windows:

```
%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe
```

| | |
| --- | --- |
| **OS** | Windows 10 or 11 |
| **Runtime** | .NET Framework **4.x**, already part of Windows 10/11 |
| **Compiler** | the in-box `csc.exe` above, already part of Windows |
| **You need to install** | nothing |

There is no SDK to pick here. The compiled assembly carries no `TargetFrameworkAttribute` and links
against the framework assemblies sitting in the compiler's own folder, so it runs on **any**
.NET Framework 4.x and is not pinned to 4.8. The source only uses `System`, `System.Drawing` and
`System.Windows.Forms` (all .NET 2.0-era) plus ordinary Windows calls, and no C# syntax newer than
what the in-box compiler understands.

Only if you are on an old OS that somehow lacks a 4.x runtime:
get one from https://dotnet.microsoft.com/en-us/download/dotnet-framework

Optional, purely if you want a full toolchain anyway: Build Tools for Visual Studio 2022,
https://aka.ms/vs/17/release/vs_BuildTools.exe. Not needed to build this.

### Build it

```cmd
build.cmd
```

That writes `Gus.exe` into the repository root. The script embeds every sprite sheet and frame map
from `source\moves\` into the executable as managed resources, which is why the finished `.exe` is
self-contained and needs no sidecar files.

Builds are repeatable: the same source and the same compiler give the same file, byte for byte. The
compiler normally stamps in the time and a random ID, so the script replaces both with fixed values.

## Repository layout

```
build.cmd            makes Gus.exe: start here
README.md
LICENSE
.gitignore
.gitattributes
animated/
  *.gif              every move, as GIFs
source/
  Gus.cs             the entire program, about 500 lines of C#
  gus.ico            application icon
  moves/             36 sprite sheets and their frame maps
  art/               the script that draws all of the above pictures
```

`Gus.exe` is build output and is deliberately **not** committed. Run `build.cmd` to produce
your own copy.

## How the animation works

Every move is a pair of files in `source\moves\`: a PNG sprite sheet and a `.txt` frame map with
the same name. The first line of the map is `loop` or `once`; each following line is one frame:

```
x  y  w  h  dx  dy  ms
```

`x y w h` crops the frame out of the sheet, `dx dy` places it relative to Gus's feet, and `ms` is
how long it holds. Walking, looking, waving, dancing, sitting, napping, teetering, dangling, landing and
falling are all just that format: no animation library, no asset pipeline.

### Changing the art

Nobody draws the frames by hand. `source\art\draw_gus.py` is a puppet: one set of parts, plus a
short function per move that says where each part goes. The body is a real 3D box seen from one fixed
angle, and the face is drawn in the plane of the screen, so it stays there in every move. To redraw:

```cmd
pip install pillow
python source\art\draw_gus.py            (everything)
python source\art\draw_gus.py walk nap   (only those moves)
build.cmd
```

You only need Python for this. Building the program does not use it.

## Animations

Every move as an animated GIF, so they are easy to review without building anything. The program
itself loads the PNG sheets in `source\moves\`, not these GIFs.

<table>
  <tr>
    <td align="center"><img src="animated/idle.gif" width="200" alt="Idle"><br><b>Idle</b></td>
    <td align="center"><img src="animated/look.gif" width="200" alt="Look around"><br><b>Look around</b></td>
    <td align="center"><img src="animated/walk.gif" width="200" alt="Walk"><br><b>Walk</b></td>
  </tr>
  <tr>
    <td align="center"><img src="animated/wave.gif" width="200" alt="Wave"><br><b>Wave</b><br><sub>click</sub></td>
    <td align="center"><img src="animated/dance.gif" width="200" alt="Dance"><br><b>Dance</b><br><sub>click again</sub></td>
    <td align="center"><img src="animated/sitdown.gif" width="200" alt="Sit down"><br><b>Sit down</b></td>
  </tr>
  <tr>
    <td align="center"><img src="animated/sit.gif" width="200" alt="Sit"><br><b>Sit</b></td>
    <td align="center"><img src="animated/standup.gif" width="200" alt="Stand up"><br><b>Stand up</b></td>
    <td align="center"><img src="animated/nap.gif" width="200" alt="Nap"><br><b>Nap</b></td>
  </tr>
  <tr>
    <td align="center"><img src="animated/teeter.gif" width="200" alt="Teeter"><br><b>Teeter</b><br><sub>at the edge of a window</sub></td>
    <td align="center"><img src="animated/air.gif" width="200" alt="Fall"><br><b>Fall</b></td>
    <td align="center"><img src="animated/dangle.gif" width="200" alt="Dangle"><br><b>Dangle</b><br><sub>picked up</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="animated/land.gif" width="200" alt="Land"><br><b>Land</b><br><sub>a short fall</sub></td>
    <td align="center"><img src="animated/crash.gif" width="200" alt="Crash"><br><b>Crash</b><br><sub>a long fall</sub></td>
    <td align="center"><img src="animated/push.gif" width="200" alt="Push"><br><b>Push</b><br><sub>another Gus</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="animated/shoved.gif" width="200" alt="Shoved"><br><b>Shoved</b><br><sub>by another Gus</sub></td>
    <td></td>
    <td></td>
  </tr>
</table>

## Tech notes

- One C# file, built against .NET Framework 4.x, using only WinForms and GDI.
- Zero third-party dependencies and no NuGet packages.
- Reads window rectangles so it can work out where to stand.
- The ~17 MB output is almost entirely sprite art, which is why it is gitignored rather than
  committed.

## Credit

- The desktop-pet idea descends from `sheep.exe` (Dave Hyatt, 1996).
- Gus is an original character, made for this project.

## License

[CC0 1.0](LICENSE): public domain. Copy it, change it, sell it, put Gus in your own thing. No need to
ask, and no need to give credit.
