# The film

40 seconds, 84 beats at 126 BPM, in 16:9 and 9:16. Made with [Bloodshot](https://github.com/anomalyco/bloodshot) 0.1.0 (MIT).

    pip install -r requirements-dev.txt
    python tools/fetch_corpora.py --fonts            0. the sample fonts
    python promo/film_data.py                        1. text and lines, from the converted fonts
    wsl -d bloodshot -u root bash promo/render.sh     2. both films and their posters, into promo/out

* `film/main.blood` is the film: scenes, motion and sound. Everything on screen and in the ears is made in code.
* `film_data.py` holds the words. It draws every typing step with the shapes and lines of the real converted
  fonts, because Bloodshot does not join Arabic letters. Only the way a line grows and leaves is animation.
* Converted fonts are kept in `.cache`. Delete it after a change to the rules.
* To look at single frames: `promo/build.sh --stills target/look --at 3.9s,12s --no-verify`.

Bloodshot runs in a WSL system of its own called `bloodshot` (Arch Linux, checkout in `/root/bloodshot`,
commit 476b3f0). `wsl --unregister bloodshot` removes it with everything in it.
