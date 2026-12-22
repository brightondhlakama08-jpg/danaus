# Monavale Vlei: sources and licences

Built by `scripts/build_monavale.py`. Run it again to download everything afresh.
These files keep their own licences, listed here. The plugin's GPL does not cover them.

## Photos

Each was made smaller and saved without its camera data. Nothing else was changed.

| File | Title | Photographer | Licence | Source |
| --- | --- | --- | --- | --- |
| `photos/cuckoo-finch.jpg` | Anomalospiza imberbis, Monavale Vlei, Harare, Zimbabwe 1.jpg | I.C. Riddell | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0) | [Commons page](https://commons.wikimedia.org/wiki/File:Anomalospiza_imberbis,_Monavale_Vlei,_Harare,_Zimbabwe_1.jpg) |
| `photos/sedge.jpg` | Scleria foliosa iNaturalist.jpg | I.C. Riddell | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0) | [Commons page](https://commons.wikimedia.org/wiki/File:Scleria_foliosa_iNaturalist.jpg) |
| `photos/yellow-warbler.jpg` | Iduna natalensis 57998529.jpg | I.C. Riddell | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0) | [Commons page](https://commons.wikimedia.org/wiki/File:Iduna_natalensis_57998529.jpg) |
| `photos/striped-crake.jpg` | Striped crake (Aenigmatolimnas marginalis) 02.jpg | I.C. Riddell | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0) | [Commons page](https://commons.wikimedia.org/wiki/File:Striped_crake_(Aenigmatolimnas_marginalis)_02.jpg) |
| `photos/harare-from-the-air.jpg` | Harare skyline.jpg | Radozw | [CC BY-SA 3.0](http://creativecommons.org/licenses/by-sa/3.0/) | [Commons page](https://commons.wikimedia.org/wiki/File:Harare_skyline.jpg) |
| `photos/water-hyacinth.jpg` | Pontederia crassipes 68803053 in Zimbabwe.jpg | I.C. Riddell | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0) | [Commons page](https://commons.wikimedia.org/wiki/File:Pontederia_crassipes_68803053_in_Zimbabwe.jpg) |
| `photos/fish-eagle.jpg` | African fish eagle, Haliaeetus vocifer, at Lake Chivero, Harare, Zimbabwe (21746596178).jpg | Derek Keats | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0) | [Commons page](https://commons.wikimedia.org/wiki/File:African_fish_eagle,_Haliaeetus_vocifer,_at_Lake_Chivero,_Harare,_Zimbabwe_(21746596178).jpg) |

## Map data

| File | What it is | Licence and credit |
| --- | --- | --- |
| `data/monavale.gpkg`: roads, buildings, downstream, lake | OpenStreetMap, through its API | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/), © OpenStreetMap contributors |
| `data/monavale.gpkg`: site | [Ramsar site 2107](https://rsis.ramsar.org/ris/2107), point 17°48'22"S 31°00'26"E | Ramsar Sites Information Service |
| `data/wet_*.tif`, `data/moisture_wet.tif` | Sentinel-2 scene `S2A_36KTF_20250402_0_L2A`, 2 April 2025 | Contains modified Copernicus Sentinel data 2025 |
| `data/dry_*.tif`, `data/moisture_dry.tif` | Sentinel-2 scene `S2B_36KTF_20251012_0_L2A`, 12 October 2025 | Contains modified Copernicus Sentinel data 2025 |
| `data/elevation.tif` | Copernicus DEM GLO-30 | Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA; all rights reserved |
| `data/built_1990.tif`, `data/built_2020.tif` | GHS-BUILT-S R2023A, share of each 100 m square | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), European Commission, Joint Research Centre |

`moisture_*.tif` is (B08 - B11) / (B08 + B11), times 100. It reads water in plants and soil.

## Facts in the story

- Ramsar status, date, and what the wetland does: [Ramsar site 2107](https://rsis.ramsar.org/ris/2107).
- The Marimba River and Lake Chivero as Harare's main water source: [Mongabay](https://news.mongabay.com/2024/10/community-led-wetland-restoration-may-hold-key-to-harares-water-crisis/).
- Every number about water, buildings, distance and height is measured from the files above.

## Known limits

- OpenStreetMap has no outline for the vlei, so the project shows the Ramsar point, not a boundary.
- The wet-season picture is from the end of the rains. Earlier scenes were too cloudy.
