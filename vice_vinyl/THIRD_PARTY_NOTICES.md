# Third-party notices

ViceVinyl can write game files because other people worked out the formats and shared their code. Thank you.
ViceVinyl itself is GPL-3.0-or-later. The parts below come from projects under the MIT License, whose text is at the end.

| Project | Author | What ViceVinyl uses (all in `game.py`) |
|---|---|---|
| [vicerpf](https://github.com/0x000NULL/vicerpf) | Ethan Aldrich (0x000NULL) | Reading and rebuilding `.ttpf` texture stores; the PSIN file format, its block rules and its checksum. Rewritten in Python from `src/ttpf.rs`, `src/pso.rs` and `docs/FORMAT.md` |
| [VISE](https://github.com/letilav0/VISE) | letilav0 | The `.dgtex` file format, the mip and tile layout, and the BC7 mode 6 encoder that ours grew from. Adapted from `scripts/stream-texture` |
| [bcpack-rs](https://github.com/Ahmet-Dedeler/bcpack-rs) | Ahmet Dedeler | The texture store layout and mip chain that vicerpf builds on |
| [forge9](https://github.com/nineforge0/forge9) | nineforge0 | The PSIN reader that vicerpf's is adapted from |
| [Mesa](https://gitlab.freedesktop.org/mesa/mesa), addrlib | Advanced Micro Devices, Inc. | The Gfx10 tile patterns, by way of VISE. The 64 KB one was corrected here against the game's textures |

Also learned from, no code used: [Kerosene](https://github.com/ACDevkit/Kerosene) by ACDevkit and contributors (PSIN notes),
[SixNG](https://github.com/holdmysocks/SixNG) by holdmysocks (what the sticker records mean), and the list
[awesome-gta6-reverse-engineering](https://github.com/Ahmet-Dedeler/awesome-gta6-reverse-engineering).

The mod folders ViceVinyl writes are loaded by VISE's `vise-vfs` and `vise-textures`, or by the
[vicerpf mod loader](https://github.com/0x000NULL/vicerpf-modloader). They are not included. None of these projects is
responsible for ViceVinyl; report problems here first.

## MIT License

Copyright (c) 2026 Ethan Aldrich (vicerpf)
Copyright (c) 2026 letilav0 (VISE)
Copyright (c) 2026 Ahmet Dedeler (bcpack-rs)
Copyright (c) 2026 nineforge0 (forge9)
Copyright (C) 2007-2026 Advanced Micro Devices, Inc. All rights reserved. (Mesa addrlib)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
