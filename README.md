![ViceVinyl](images/header.webp)

<p align="center">
  <a href="https://github.com/ttolerantss/ViceVinyl/tree/main/dist"><img src="https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fttolerantss%2FViceVinyl%2Fmain%2Fvice_vinyl%2Fblender_manifest.toml&amp;query=%24.version&amp;prefix=v&amp;style=flat-square&amp;label=version&amp;color=e8112d&amp;labelColor=050505" alt="Version"></a>
  <a href="#install"><img src="https://img.shields.io/badge/Blender-5.1%2B-8a1a7a?style=flat-square&amp;labelColor=050505" alt="Blender 5.1 or newer"></a>
  <a href="#limits"><img src="https://img.shields.io/badge/GTA%20VI-1.0.2.1-1a2cff?style=flat-square&amp;labelColor=050505" alt="GTA VI 1.0.2.1"></a>
  <a href="#limits"><img src="https://img.shields.io/badge/status-early%20version-1e9bf0?style=flat-square&amp;labelColor=050505" alt="Status: early version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-5cf0d0?style=flat-square&amp;labelColor=050505" alt="GPL-3.0-or-later license"></a>
</p>

# ViceVinyl

A Blender add-on for making GTA VI vehicle liveries. Place decals by dragging a box on the car, keep them off trim and pillars with masks, or use one image as a full wrap, then export everything with the positions written as the game's own values.

It works with any GTA VI vehicle, not only police and fire. **No game files are included.** You need to bring your own vehicle model.

Status: early version. It can build a mod folder for the game. The method works in the game, but a complete livery has not been tried yet (see Limits).

## Install

1. Blender 5.1 or newer.
2. Edit > Preferences > Get Extensions > the arrow at the top right > **Install from Disk**, and pick the `vice_vinyl` zip.
3. In the 3D view press **N** and open the **ViceVinyl** tab.

## Prepare a vehicle

Do this once per car, then save the file. Getting the model out of the game and into Blender is up to you. The import must keep these, because the decals depend on them:

| What | Where the game keeps it |
|---|---|
| Decal map | third UV map of the mesh |
| Panel numbers, paint | second vertex colour, alpha |
| Panel numbers, glass | first vertex colour, red |

The car must be real size, stand upright, and face +Y.

1. Select the car's body and window meshes.
2. Open **Prepare a vehicle** and press **Look at the selected meshes**.
3. Mark the bodywork material as **Paint** and the windows as **Glass**. Leave the rest alone. The add-on guesses from the names, so check it.
4. Press **Prepare vehicle**. It lists the panels it found and says what is wrong if something is missing. Your materials keep their look; decals are laid on top.

**No panel numbers in your import?** Turn off "Read panel numbers", prepare, then set them by hand: select faces in Edit Mode, choose a panel, press **Set panel**. Decals only show on panels they are allowed on, so this step matters.

**No decal map?** Then the import dropped it, and decals cannot be placed the way the game does it. Try another import setting.

## Place decals

1. Press **Add decal** and choose *Game decal*, *My own image* or *Full wrap*. The new decal lands in the middle of what you are looking at. You can also drop a PNG on the car.
2. It is selected in the list and has a **box on the car**. Pick another line in the list and the box jumps to that decal.
3. Drag the box:

| Grab | Does |
|---|---|
| Inside the box | Move |
| Corner | Bigger or smaller |
| Side | Stretch one way |
| Round handle | Turn. Hold Ctrl for steps of 15 degrees |

Hold Shift to go slower, press Esc while dragging to put it back. The top of the view shows the part of the car, the size in cm and the angle.

- **Look at it** turns the view to the selected decal, for when it is on the other side. **Bring it here** moves it to where you are looking.
- **Box on the car** hides the box. It also needs Blender's own gizmos on (the button at the top right of the view).
- **Images**: PNG with transparency. Game sizes are 256 to 2048 pixels, powers of two; 2 to 4 times larger is fine for previews.
- **Arrows and turn buttons**: small steps, in centimetres and degrees, along the car.
- **Copy to other side**: *Keep readable* for text and badges, *Mirror* for stripes. The copy goes to the matching panels.
- **List**: the top line is drawn on top. The eye hides a decal. Double-click to rename.
- **Where it may show**: the panels a decal may cover. A decal never shows on other panels, even if it is bigger. The game never mixes glass and bodywork in one decal, so use two for that. **Choose panels while moving** lets the panels follow the decal; panels you picked by hand are kept.
- **Swap the image**: another PNG in the same place, in every decal that uses it if you like.
- **Watch the image files**: save in Photoshop or Illustrator and the car updates.
- **Three-colour mask**: for images drawn in pure red, green and blue. Each area gets the colour you choose, so one image can serve many liveries.

Every decal is drawn from its own pixels, so a small badge stays sharp.

## Part of a panel, for one decal

Under **Where it may show**, *Only parts of a panel* gives the selected decal its own area. Other decals are not affected.

- **Draw a shape**: click points around an area and click the first point to close it. *Cut out* makes a hole, for example in the middle of a door. *Show here* does the opposite: the decal shows only inside. This gives the cleanest edges.
- **Paint faces**: drag over the faces of the car to cut them out, or to choose where the decal shows. Hold Ctrl for the opposite.
- **Select faces**: opens the bodywork in Blender's Edit Mode, so you can use its own selection tools (box, circle, linked). Then press *Show only on these*, *Add these* or *Cut these out*, and *Done*. Only select there: moving anything changes the car's shape.

Red marks where the decal does not show while you work. Press Enter to keep it, Esc to cancel. **Whole panels again** removes the area.

The area belongs to the car, so it stays in place when you move the decal. **Copy to other side** takes it along. It also appears in the list of masks, where the brush can refine it, and it counts towards the 12 masks. The game's cars are made of triangles, often long and thin ones, so an edge that follows faces can look jagged. Use a shape for a neat edge.

## Masks

A panel often includes more than paint: plastic trim, window frames, a pillar that belongs to the wing. A mask keeps decals off any area you like.

- **Pick parts**: point at the car, the part lights up, click to mask it. Shift + click takes everything of the same material, for example all plastic trim. Ctrl + click takes it away again.
- **Brush**: paint on the car. Ctrl + drag takes away. `[` and `]` change the size.
- **Draw a shape**: click points around an area, like a rear pillar, and click the first point to close it. Only what you can see inside the shape is masked.
- **Selected faces**: in Edit Mode, mask the faces you selected.

The mask is red while you work. Enter or right click keeps it, Esc cancels, Ctrl + Z goes one step back. **Both sides of the car** does the same on the other side.

You can have up to 12 masks. Each one can cut every decal, only some, or be switched off. **Show only inside** turns it around. Turn **Show in red** off before you render.

The game itself knows only whole panels. On export and in **Build for the game** the masked area is therefore cut out of the decal's image. If you move the decal later, build again. Left and right keep sharing one image when their cut-outs match.

## Full wraps

**Save paint template** writes the car's decal sheet with every panel outlined and numbered. The numbers read upright on the car, so you can see which way each panel faces. Paint on a layer above it, hide the template, save a square PNG, and use **Add a full wrap**. Decals go on top of it.

## Save and export

- **Save / Open**: a small project file with the images in a folder beside it.
- **Flat sheet**: all decals in one PNG, 2048 to 8192.
- **Export images and values**: a folder with
  - `textures/`: every image used
  - `game_values.json`: for each decal, bottom layer first: `UVSet`, `ScaleX/Y`, `TranslationX/Y`, `Rotation`, `Indices` (panels), layer numbers, mask and reflective colours
  - `flat_sheet.png`

`game_values.json` can be opened again with **Open**.

Good to know: scale is inverse (20 is one twentieth of the sheet), a negative scale is a flip, and the game stores these numbers in half precision. The add-on uses the same precision, so the preview is what the numbers say.

## Build for the game

This puts your decals in place of one of the game's own liveries. No game file is changed: a mod loader hands the game your files instead. Use it in story mode only.

You need the vehicle's `livery_library` folder (see Game decals) and one of these loaders:

- **VISE**: `vise-vfs.asi` and `vise-textures.asi` in your launcher's plugins folder. Small files. Start with this one.
- **vicerpf mod loader**: `vicerpf_mods.dll`. ViceVinyl then copies whole texture stores, about 850 MB each. Do not use both loaders together.

1. **Game folder**: pick the folder with `data.rpf` in it. It is only read.
2. **Build for the game**. It already picks the livery that suits your decals best. Choose another under **Replace** if you like; the box below says if it fits.
3. Follow the `READ ME.txt` in the new folder: what to copy where, how to check the log, how to undo it.
4. VISE only: pick your **Launcher folder** (the one with `plugins` in it), then press **Copy texture files for VISE**.

Why step 4: VISE's image loader only works if it finds the game's texture files at `data\ttdb` in the launcher folder, or in a folder called `game` next to it. If your game is anywhere else, it switches itself off: decals move, but your images do not show. The button copies only the files your liveries change, about 200 to 900 MB each. It shows the list first, only reads the game folder, and never writes over a file. After a game update, delete the old copies and press it again.

What to know:

- **Slots.** Every game livery has a fixed number of decals, 3 to 14 on the first car this was made for. You can use fewer; the rest is moved off the car. You cannot use more.
- **Images.** Each slot keeps its image size, from 256 x 32 to 1024 x 1024 or 2048 x 256. Your image is resized to that, and its shape on the car stays right. Two slots often share one image, which suits left and right.
- **Colours.** Many slots only mix three fixed colours. ViceVinyl finds the nearest mix, warns when it is a little off, and refuses when it is far off.
- **Shared slots.** Some images and positions are used by other liveries or other vehicles, and those change too. The box names them. Pick a livery that shares nothing if you can.
- **Two liveries at once.** All positions are in one file. When you build the second livery, choose the first one's `sticker_layout_presets.zmt` under **Add to**.
- **Full wraps** go into a normal slot, at most 1024 pixels for the whole car, so they look soft. Large shapes work, small text does not.

## Game decals (optional)

If a folder called `livery_library` sits next to the .blend, the tab also offers the game's own decals and liveries as starting points. The add-on does not come with one. The layout of that folder is described by `library.py`.

**Add decal > Game decal** shows them all as pictures. Filter by kind (badges, lettering, stripes...) or by livery. Search looks at the name, the liveries that use it and the part of the car, so `coast guard door` works. Click a name to add it, either where you are looking or at the game's own spot. The window stays open, so you can add several. The same pictures are in the **Game decals** panel.

**Unit numbers** on police cars are not decals. The game writes them on a small plate of their own, so they are not in the list and stay on the car when you replace that livery. **Start from** and **Build for the game** say when a livery has one, if the library knows it (`unit_number`).

## Limits

- Confirmed in the game (VODKA with VISE, December 2026): one moved decal and one replaced image. A complete livery, a masked decal and the vicerpf loader have not been tried in the game. Those files are checked by reading them back and repainting the car from them.
- It replaces a game livery. Adding a new one next to them is not possible yet, because the list of liveries sits in an archive that would have to be rebuilt and its signature check turned off.
- Made for version 1.0.2.1 of the Xbox build. After a game update, build again.
- `Location`, `SizeCategory` and `AspectRatio` are not understood. New decals get the values most game decals of that shape have.
- Opacity does not exist in the game's records. On export it is put into the image.
- Reflective values are saved but not shown, and **Build for the game** cannot change them: a slot keeps the game's own.
- Panel names are for cars. Trucks, boats, bikes and aircraft reuse numbers for other parts.
- On a few vehicles both sides share one spot on the sheet. Decals and the game values handle that; the flat sheet and the paint template cannot.

## Tests

Background Blender, with a vehicle file of your own that has a `livery_library` beside it. They write a file called `saved_test.blend` next to it:

```
blender -b --factory-startup car.blend -P tests/test_controls.py -- output_folder
blender -b --factory-startup car.blend -P tests/test_prepare.py
blender -b --factory-startup car.blend -P tests/test_masks.py -- output_folder
blender -b --factory-startup car.blend -P tests/test_areas.py -- output_folder
blender -b --factory-startup car.blend -P tests/test_build.py -- output_folder game_folder game|own|wrap|mask|store|copy
blender -b --factory-startup -P tests/test_game.py -- game_folder livery_library output_folder places|read|encode|store
```

## Credits

The game file code is built on [vicerpf](https://github.com/0x000NULL/vicerpf) by Ethan Aldrich and [VISE](https://github.com/letilav0/VISE) by letilav0, with [bcpack-rs](https://github.com/Ahmet-Dedeler/bcpack-rs) by Ahmet Dedeler, [forge9](https://github.com/nineforge0/forge9) by nineforge0 and Mesa's addrlib by AMD behind them. What came from where, and the licences: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

ViceVinyl is GPL-3.0-or-later, see [LICENSE](LICENSE). ViceVinyl is a fan project and is not connected to Rockstar Games or Take-Two Interactive.
