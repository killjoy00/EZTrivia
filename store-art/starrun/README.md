# Star/Run US English store artwork

The six game views come from StarRun's offscreen Godot renderer, using a seeded combat fixture with in-memory progress. Capture job [51498692037](https://github.com/killjoy00/EZTrivia/actions/runs/51498692037) rendered both sets. The file names preserve the source scene and frame. Captions and the outer frame sit outside the full game viewport. The header art is a new illustration based on the game's Vanguard sprite. Apple receives a text-free header and Play receives a branded crop.

| Destination | Game source | Images |
| --- | --- | --- |
| Apple iPhone 1.1 editable draft | b5e371bec08b175e16f7eb27d51b04d151ea4837 | 1320×2868 and 3840×1646 header |
| Play production 17 | c70c9210731de5b658913d0471cc082b903329e0 | 1080×1920 and 1024×500 feature graphic |

Run `python3 Scripts/starrun_gallery/publish.py validate` from the repository root. Only a main push changing the artwork checksum manifest requests a store sync. Do not run the legacy Play full-listing generator to sync these images. That workflow uses the previous art and can overwrite these placements.

Apple processes the originals before existing placements change. Previous images stay in the library. Google Play stages both image groups in one edit and checks the saved order in a second edit. A successful run confirms the store records, without establishing public review or availability.
