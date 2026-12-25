# Proseform Open icon

The native icon uses the same simple original geometric artwork as the reviewed public browser source: a rounded slate square, ivory manuscript outline and three rules. The SVG contains no imported pixels, private branding, generated scene art, embedded metadata, fonts or external asset references. Its only difference from the browser SVG is an explicit 1024 × 1024 rasterization size.

`generate_open_icon.py` regenerates the ICNS locally using macOS's existing asset tools. It creates and checks the ten standard iconset representations from 16 to 1024 px, removes ancillary PNG metadata before and after icon packaging, and validates the resulting ICNS length. No model, image service or network is required. The 128 px and 1024 px results were inspected and the ICNS decoded successfully with `iconutil`.

Source code and neutral design are provided with the repository license. No third-party asset license is claimed or implied.
