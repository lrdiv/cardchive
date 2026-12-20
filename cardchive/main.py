import argparse

from .ui.app import App


def main() -> None:
    ap = argparse.ArgumentParser(prog="cardchive",
                                 description="archive.org live-music player")
    ap.add_argument("--fullscreen", action="store_true",
                    help="fullscreen, scaled to the display (use on the device)")
    ap.add_argument("--scale", type=int, default=4,
                    help="window scale factor on desktop (default 4)")
    args = ap.parse_args()
    App().run(scale=args.scale, fullscreen=args.fullscreen)


if __name__ == "__main__":
    main()
