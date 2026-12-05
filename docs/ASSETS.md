# Midnight Mansion: asset sources and licences

Every asset below is CC0 1.0 (public domain dedication): free to use, change and redistribute, no attribution required. Authors are credited anyway. Raw downloads live in `var/downloads/` and are not committed; `scripts/fetch_assets.py` fetches them again and checks their checksums.

| Asset | Kind | Authors | Source | Licence |
|---|---|---|---|---|
| Arm Chair 01 (`ArmChair_01`) | model | Kirill Sannikov | [Poly Haven](https://polyhaven.com/a/ArmChair_01) | CC0 1.0 |
| Classic Console 01 (`ClassicConsole_01`) | model | Kirill Sannikov | [Poly Haven](https://polyhaven.com/a/ClassicConsole_01) | CC0 1.0 |
| Classic Nightstand 01 (`ClassicNightstand_01`) | model | Kirill Sannikov | [Poly Haven](https://polyhaven.com/a/ClassicNightstand_01) | CC0 1.0 |
| Gothic Cabinet 01 (`GothicCabinet_01`) | model | Kirill Sannikov | [Poly Haven](https://polyhaven.com/a/GothicCabinet_01) | CC0 1.0 |
| Gothic Commode 01 (`GothicCommode_01`) | model | Kirill Sannikov | [Poly Haven](https://polyhaven.com/a/GothicCommode_01) | CC0 1.0 |
| Chandelier 01 (`Chandelier_01`) | model | Kirill Sannikov | [Poly Haven](https://polyhaven.com/a/Chandelier_01) | CC0 1.0 |
| Lantern 01 (`Lantern_01`) | model | Rajil Jose Macatangay | [Poly Haven](https://polyhaven.com/a/Lantern_01) | CC0 1.0 |
| Wooden Chair 01 (`WoodenChair_01`) | model | Jake Mobley | [Poly Haven](https://polyhaven.com/a/WoodenChair_01) | CC0 1.0 |
| Wooden Table 01 (`WoodenTable_01`) | model | Ethan Place | [Poly Haven](https://polyhaven.com/a/WoodenTable_01) | CC0 1.0 |
| Shelf 01 (`Shelf_01`) | model | Gabriel Radić | [Poly Haven](https://polyhaven.com/a/Shelf_01) | CC0 1.0 |
| Book Encyclopedia Set 01 (`book_encyclopedia_set_01`) | model | John Malcolm | [Poly Haven](https://polyhaven.com/a/book_encyclopedia_set_01) | CC0 1.0 |
| Brass Candleholders (`brass_candleholders`) | model | Tina | [Poly Haven](https://polyhaven.com/a/brass_candleholders) | CC0 1.0 |
| Brass Goblets (`brass_goblets`) | model | Tina | [Poly Haven](https://polyhaven.com/a/brass_goblets) | CC0 1.0 |
| Fancy Picture Frame 01 (`fancy_picture_frame_01`) | model | Rico Cilliers, Rob Tuytel | [Poly Haven](https://polyhaven.com/a/fancy_picture_frame_01) | CC0 1.0 |
| Chess Set (`chess_set`) | model | Riley Queen | [Poly Haven](https://polyhaven.com/a/chess_set) | CC0 1.0 |
| Drawer Cabinet (`drawer_cabinet`) | model | Ulan Cabanilla | [Poly Haven](https://polyhaven.com/a/drawer_cabinet) | CC0 1.0 |
| Sofa 01 (`Sofa_01`) | model | Kirill Sannikov | [Poly Haven](https://polyhaven.com/a/Sofa_01) | CC0 1.0 |
| Rockingchair 01 (`Rockingchair_01`) | model | Jorge Camacho | [Poly Haven](https://polyhaven.com/a/Rockingchair_01) | CC0 1.0 |
| Diagonal Parquet (`diagonal_parquet`) | texture | Jenelle van Heerden, Sergej Majboroda | [Poly Haven](https://polyhaven.com/a/diagonal_parquet) | CC0 1.0 |
| Dark Paneled Wood (`dark_paneled_wood`) | texture | Dimitrios Savva | [Poly Haven](https://polyhaven.com/a/dark_paneled_wood) | CC0 1.0 |
| Decrepit Wallpaper (`decrepit_wallpaper`) | texture | Rob Tuytel | [Poly Haven](https://polyhaven.com/a/decrepit_wallpaper) | CC0 1.0 |
| White Plaster 02 (`white_plaster_02`) | texture | Rob Tuytel | [Poly Haven](https://polyhaven.com/a/white_plaster_02) | CC0 1.0 |
| Dirty Carpet (`dirty_carpet`) | texture | Rohit Seervi | [Poly Haven](https://polyhaven.com/a/dirty_carpet) | CC0 1.0 |
| Marble 01 (`marble_01`) | texture | Rob Tuytel | [Poly Haven](https://polyhaven.com/a/marble_01) | CC0 1.0 |
| Fabric Leather 02 (`fabric_leather_02`) | texture | Rob Tuytel | [Poly Haven](https://polyhaven.com/a/fabric_leather_02) | CC0 1.0 |
| Floral Jacquard (`floral_jacquard`) | texture | Rico Cilliers, colormass | [Poly Haven](https://polyhaven.com/a/floral_jacquard) | CC0 1.0 |
| Red Brick (`red_brick`) | texture | Rob Tuytel | [Poly Haven](https://polyhaven.com/a/red_brick) | CC0 1.0 |
| Moonlit Golf (`moonlit_golf`) | hdri | Greg Zaal | [Poly Haven](https://polyhaven.com/a/moonlit_golf) | CC0 1.0 |
| Satara Night (No Lamps) (`satara_night_no_lamps`) | hdri | Greg Zaal | [Poly Haven](https://polyhaven.com/a/satara_night_no_lamps) | CC0 1.0 |

## Other sources

| Asset | Source | Licence | Notes |
|---|---|---|---|
| MPFB 2.0.18 (Blender add-on) | [Blender Extensions](https://extensions.blender.org/add-ons/mpfb/) | GPL-3.0 (the add-on); characters it outputs are CC0 | Used inside Blender only; not shipped |
| MakeHuman system assets | [MakeHuman community](https://static.makehumancommunity.org/assets/assetpacks/makehuman_system_assets.html) | CC0 1.0 | Skins, eyes, hair, eyebrows, clothes for the characters |
| MakeHuman face packs (ARKit face units, Meta visemes) | Shipped with MPFB 2.0.18 | CC0 1.0 | Facial expressions, blinks, eye direction and lip-sync shapes on the characters |
| CMU Graphics Lab Motion Capture Database, BVH conversion for Poser ("Poser-friendly" set: clips 18_08, 07_04, 16_17, 16_19, 69_73) | [mocap.cs.cmu.edu](http://mocap.cs.cmu.edu/) | Free to use, including commercially; acknowledgement requested | Retargeted onto the characters (`art/blender/retarget.py`). "The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217." |
| Universal Animation Library | [Quaternius](https://quaternius.com/packs/universalanimationlibrary.html) | CC0 1.0 | Not used: the itch.io download was blocked by the network's certificate inspection; CMU motion capture was used instead |
| Arthur Graves (butler), Ada Finn (housemaid), Vivienne Marchetti (singer) and the detective's hands | Built with MPFB from the assets above (`art/characters/*.json`, `art/blender/build_character.py`, `build_hands.py`; the dresses tailored by `art/blender/maid.py`) | CC0 1.0 (derived from CC0 assets) | `web/public/assets/mansion/characters/`. From the MakeHuman system assets: the women's suit (female_elegantsuit01, made into the housemaid's dress and the singer's gown), the ponytail01 hair (its tail replaced by a bun made in code), the young_caucasian_female and young_caucasian_female2 skins, and the body target measure-shoulder-dist-decr (shipped with MPFB, CC0). The cap's lace, the apron and the pearls are made in code (own work). |
| Procedural textures in the engine benchmark | Generated in code (`web/app/bench/spec.ts`) | Own work | |
