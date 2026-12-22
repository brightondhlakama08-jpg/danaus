RUKATO PRACTICE PACK
Danaus training by AFINA Environmental and Marketing Consultants

Rukato District is FICTIONAL. Its wards, organisations, water points and people are made up for training.
The shapes sit over real terrain only so the coordinates look like Zimbabwe; nothing here describes the real places under it.
Photos are illustrations, not real photos.

START
1. Unzip the whole folder and keep its structure.
2. Open rukato_practice.qgz in QGIS (Project > Open).
3. Follow Module 2 in your workbook: add data/water_points.csv as points, fix the mistakes, save to rukato.gpkg.
   If the project will not open, drag data/rukato_wards.gpkg into QGIS and add all its layers. They come styled.

WHAT IS INSIDE
rukato_practice.qgz                    QGIS project (layers: services, roads, rivers, rukato_wards, district, OpenStreetMap)
START_HERE.pdf                         Two-page guide with a map
data/rukato_wards.gpkg                 Base layers in WGS 84 (EPSG:4326), styles stored inside
data/water_points.csv                  KoboToolbox-style survey export, 51 rows, mistakes included on purpose
data/paper_forms.pdf                   GPS back-up forms for three water points
data/geojson/                          The base layers as GeoJSON
media/photos/                          Seven illustrated field photos, named by water point code
media/sound/stream_ambience_30s.mp3    Sound bed for Module 4 (synthetic, made with a noise generator)
media/voiceover_script_chapter1.txt    Script for your own voice-over
story/story_plan_example.txt           Example five-chapter plan

SURVEY COLUMNS (water_points.csv)
wp_id, wp_name, wp_type (borehole, protected_well, spring), status (working, needs_repair, broken), users_per_day,
committee (yes/no), last_repair, depth_m, photo, consent_photo (yes, no, no_people), notes,
_gps_latitude and _gps_longitude (decimal degrees, WGS 84: use these for Y and X), _uuid and _submission_time (Kobo record id and upload time).

LICENCE
Data, photos and sound: CC BY 4.0. Credit: AFINA Environmental and Marketing Consultants.
Background map: (c) OpenStreetMap contributors, loaded online from tile.openstreetmap.org and not included. Light use only, as in a training room.
