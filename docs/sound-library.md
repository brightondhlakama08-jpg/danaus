# Adding sounds to the library

The sounds are CC0, but BigSoundBank's policy puts audio files off limits to automated tools. A person must download them. Never script these downloads.

1. Open a page below in your browser.
2. Choose **MP3**, then click **Download**.
3. Save the file in a `sound_sources` folder at the top of this repository, named with the sound number, such as `1289.mp3`.
4. Run the build:

```bash
python scripts/build_sound_library.py
```

The script reports anything still missing. `sound_sources/` is not committed.

| Sound | Number | Page |
|---|---|---|
| Rain | 1289 | https://bigsoundbank.com/rain-on-concrete-s1289.html |
| River | 3137 | https://bigsoundbank.com/watercourse-5-2-s3137.html |
| Evening birds | 1859 | https://bigsoundbank.com/evening-birds-s1859.html |
| Night insects | 0426 | https://bigsoundbank.com/nocturnal-insect-3-s0426.html |
| Wind in grass | 0908 | https://bigsoundbank.com/wind-in-tall-grass-s0908.html |
| City traffic | 0608 | https://bigsoundbank.com/street-and-roads-s0608.html |
| Market crowd | 2728 | https://bigsoundbank.com/outdoor-market-1-s2728.html |
| Thunder | 2718 | https://bigsoundbank.com/thunder-s2718.html |
| Fire crackle | 0030 | https://bigsoundbank.com/fireplace-1-s0030.html |
| Waves | 0266 | https://bigsoundbank.com/sea-waves-s0266.html |
| Footsteps on gravel | 3202 | https://bigsoundbank.com/footsteps-on-gravels-3-s3202.html |

## Listen before you ship

These are not African recordings. Check each one:

- **Evening birds:** generic birds, not Southern African species.
- **Market crowd:** a French market. Any speech you can hear is French.
- **Thunder:** the page doesn't say how distant it is.
- **Night insects:** there are no frogs. No CC0 frog recording was found.
- **City traffic:** the place isn't stated.
- **Fire crackle:** a closed fireplace, not a veld fire.

BigSoundBank runs on donations. If this library is useful, consider supporting it.
