# 🐍 Snake

A polished, single-file **Snake game** written in pure Python with `tkinter`. No external libraries, no image or sound assets: graphics are drawn on a canvas and sound effects are synthesized in code.

<p align="center">
  <a href="assets/demo.mp4">
    <img src="assets/demo.gif" alt="Snake gameplay demo" width="360">
  </a>
  <br>
  <sub>Click the preview to watch the full gameplay video.</sub>
</p>

---

## Features

- **Smooth movement**: the snake glides between grid cells instead of jumping.
- **Menu screen** with animated title, selectable difficulty, snake color, wall mode and sound.
- **3 difficulties**: Easy, Normal and Hard, each with its own speed and stone count.
- **4 snake skins**: Green, Blue, Gold and an animated Rainbow.
- **Special food**: golden apples (3 points) and blue berries (temporary slow-down).
- **Levels and themes**: every 6 points the background theme changes and new stones appear.
- **Wrap-around mode**: pass through the edges instead of hitting the wall.
- **Persistent high scores**, tracked separately for each difficulty and wall mode.
- **Visual polish**: particle effects, drop shadows, a tapered tail, a swallow bump, a flicking tongue and a death explosion.
- **Built-in sound effects** generated at startup (can be toggled at any time).

## Requirements

- Python **3.8+**
- `tkinter` (included with most Python installers)
  - Debian/Ubuntu: `sudo apt install python3-tk`
- *Optional, for sound on Linux:* one of `paplay`, `aplay` or `play` (SoX). Windows and macOS work out of the box.

The game runs without sound if no player is found.

## Quick Start

```bash
git clone https://github.com/ka707neki/snake-game.git
cd snake-game
python snake.py
```

## Controls

| Key | Action |
| --- | --- |
| `↑ ↓ ← →` / `W A S D` | Move the snake (in the menu: navigate and change options) |
| `Enter` / `Space` | Start the game (menu) |
| `Space` / `P` | Pause / resume |
| `R` | Restart (when paused or after game over) |
| `Esc` | Back to the menu |
| `M` | Sound on / off |

## Gameplay

**Food**

| Item | Effect | Lifetime |
| --- | --- | --- |
| 🍎 Apple | +1 point, snake grows | Until eaten |
| 🟡 Golden apple | +3 points | 7 s |
| 🔵 Blue berry | +1 point, slows the snake for 5 s | 7 s |

A special item has a 25% chance to appear after each apple. Its remaining time is shown as a shrinking ring and it blinks before it disappears.

**Difficulty**

| Level | Start speed | Stones |
| --- | --- | --- |
| Easy | 120 ms / step | 1 new stone per level, up to 6 |
| Normal | 90 ms / step | 2 new stones per level, up to 10 |
| Hard | 70 ms / step | 3 at the start, +3 per level, up to 16 |

The snake gets 2 ms faster with every point (minimum 45 ms per step). You lose by hitting a wall (in Solid mode), a stone, or your own body.

## How the Code Works

Everything lives in [`snake.py`](snake.py), organized into clear sections:

| Section | Description |
| --- | --- |
| **Game settings** | Constants for board size, speeds, difficulties, skins, themes and food types. Easy to tweak. |
| **Helper functions** | Color blending (`blend`, `hsv_hex`), high-score load/save, and `segment_width` for the tapered tail and swallow bump. |
| `Sound` | Generates short `.wav` tones with `wave` and `struct` into a temp folder, then plays them with `winsound` (Windows), `afplay` (macOS) or `paplay`/`aplay`/`play` (Linux). Cleaned up on exit. |
| `Food` | Small data object: type, grid position and spawn time. |
| `SnakeGame` | The whole game: state machine, input, update logic and rendering. |

**Game states.** `SnakeGame.state` is one of `menu`, `playing`, `paused`, `dying` or `gameover`, and `on_key` routes input based on it.

**Main loop.** `loop()` runs every 25 ms (about 40 FPS) through `window.after`. Each frame calls `update(dt)` and `render()`. Game logic advances in fixed steps using a time accumulator (`step_acc`), while `blend_t()` and `display_positions()` interpolate positions between steps for smooth motion.

**Input.** `turn()` keeps a queue of up to two pending turns so fast key presses are never lost, and it blocks reversing into the snake's own body.

**Rendering.** Static elements (checkerboard floor, grid, stars, stones, menu card) are drawn once on tagged canvas layers (`bg`, `obstacle`, `ui`). Moving elements use the `dyn` tag, which is cleared and redrawn every frame. `draw_snake` renders the shadow, outline, body with pattern, head, eyes and tongue in layers.

**Effects.** A lightweight particle system (`burst`, `update_particles`, `draw_particles`, capped at 400 particles) powers food sparks, stone puffs and the death explosion.

**Persistence.** Best scores are stored in `highscores.json` next to the script, keyed by difficulty and wall mode (for example `"Normal (wrap)"`). If the file cannot be read or written, the game keeps working.

## Customization

Open the settings block at the top of `snake.py` and adjust, for example:

```python
SPACE_SIZE = 25        # grid cell size in pixels
LEVEL_EVERY = 6        # points per level
MIN_INTERVAL = 45      # fastest step time (ms)
SPECIAL_CHANCE = 0.25  # chance of special food
SLOW_DURATION = 5.0    # slow-down time (seconds)
```

You can also add entries to `DIFFICULTIES`, `SKINS` and `THEMES`, and they will appear in the game automatically (skins and difficulties in the menu, themes as levels progress).

## Project Structure

```
.
├── snake.py          # the entire game
├── assets/
│   ├── demo.gif      # README preview
│   └── demo.mp4      # full gameplay video
├── highscores.json   # created automatically on first score (git-ignored)
├── .gitignore
├── LICENSE
└── README.md
```

> `highscores.json` is listed in `.gitignore`, so personal scores are not committed.

## License

This project is licensed under the terms of the [LICENSE](LICENSE) file.
