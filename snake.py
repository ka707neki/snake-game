
"""
            Snake game built with tkinter.

        Controls
            Arrows / WASD ... move             Space / P ... pause
            R ............... play again        Esc ........ back to the menu
            M ............... sound on / off    Enter ...... start (in the menu)
"""

import atexit
import colorsys
import json
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import wave

# ---------------------------------------------------------------------------
# Game settings
# ---------------------------------------------------------------------------
GAME_WIDTH = 700
GAME_HEIGHT = 700
SPACE_SIZE = 25                          # size of one grid cell, in pixels
COLS = GAME_WIDTH // SPACE_SIZE
ROWS = GAME_HEIGHT // SPACE_SIZE

FRAME_MS = 25            # screen refresh (about 40 frames per second)
BODY_PARTS = 3           # starting length of the snake
TAIL_LENGTH = 4          # how many parts at the end get thinner
START_DELAY = 0.6        # seconds of rest before the snake starts moving
DYING_TIME = 1.0         # seconds of the death animation
SNAKE_BLINK_TIME = 0.3   # the snake flashes red, then explodes
LEVEL_EVERY = 6          # points needed for the next level
MIN_INTERVAL = 45        # fastest possible step time (milliseconds)
SPEED_GAIN = 2           # how many ms faster the snake gets per point
SPECIAL_CHANCE = 0.25    # chance of a special food after eating an apple
SLOW_DURATION = 5.0      # seconds the blue berry slows the snake
SLOW_FACTOR = 1.7        # step time multiplier while slowed
MAX_PARTICLES = 400
SHADOW_OFFSET = 3        # shadow shift in pixels

HUD_BG = "#111111"
TEXT_COLOR = "#FFFFFF"

# Difficulty: starting speed + how many stones appear
DIFFICULTIES = [
    {"name": "Easy", "interval": 120,
     "obstacle_start": 0, "obstacle_step": 1, "obstacle_max": 6},
    {"name": "Normal", "interval": 90,
     "obstacle_start": 0, "obstacle_step": 2, "obstacle_max": 10},
    {"name": "Hard", "interval": 70,
     "obstacle_start": 3, "obstacle_step": 3, "obstacle_max": 16},
]

# Snake skins: (name, head color, body color near head, body color at tail)
SKINS = [
    ("Green", "#7CFC00", "#00C000", "#006400"),
    ("Blue", "#7FE3FF", "#1E90FF", "#0B3D91"),
    ("Gold", "#FFE680", "#FFC400", "#8A6A00"),
    ("Rainbow", None, None, None),     # animated colors
]

# Background themes (they change with the level; all of them are dark)
THEMES = [
    {"name": "Classic", "c1": "#111111", "c2": "#141414", "grid": "#1e1e1e", "deco": None},
    {"name": "Midnight", "c1": "#0b1022", "c2": "#0d1328", "grid": "#141b33", "deco": "stars"},
    {"name": "Forest", "c1": "#0c1511", "c2": "#0e1914", "grid": "#15241c", "deco": None},
    {"name": "Ember", "c1": "#170f0e", "c2": "#1a1210", "grid": "#261917", "deco": None},
]
MENU_THEME = 0

# Food types
FOOD_INFO = {
    "apple": {"points": 1, "body": "#E02020", "leaf": "#32CD32",
              "spark": "#FF4040", "life": None},
    "golden": {"points": 3, "body": "#FFD700", "leaf": "#FFF3A0",
               "spark": "#FFD700", "life": 7.0},      # worth 3 points
    "slow": {"points": 1, "body": "#3FA9FF", "leaf": "#BFEFFF",
             "spark": "#7FD0FF", "life": 7.0},        # slows the snake down
}

# Direction name -> (dx, dy)
DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
OPPOSITE = {"up": "down", "down": "up", "left": "right", "right": "left"}

# Key name -> direction
KEY_DIRECTIONS = {
    "up": "up", "w": "up", "down": "down", "s": "down",
    "left": "left", "a": "left", "right": "right", "d": "right",
}

HIGH_SCORE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "highscores.json")


def clock():
    """Current time in seconds"""
    return time.monotonic()


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------
def blend(color1, color2, t):
    """Mix two '#rrggbb' colors. t=0 gives color1, t=1 gives color2"""
    t = max(0.0, min(1.0, t))
    c1 = [int(color1[i:i + 2], 16) for i in (1, 3, 5)]
    c2 = [int(color2[i:i + 2], 16) for i in (1, 3, 5)]
    r, g, b = (round(a + (b_ - a) * t) for a, b_ in zip(c1, c2))
    return "#{:02x}{:02x}{:02x}".format(r, g, b)


def hsv_hex(h, s, v):
    """Convert hue/saturation/value (0-1) to a '#rrggbb' color"""
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return "#{:02x}{:02x}{:02x}".format(int(r * 255), int(g * 255), int(b * 255))


def load_high_scores():
    """Read the best scores (one per difficulty) from disk"""
    try:
        with open(HIGH_SCORE_FILE) as f:
            data = json.load(f)
        return {str(k): int(v) for k, v in data.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def save_high_scores(scores):
    """Write the best scores to disk"""
    try:
        with open(HIGH_SCORE_FILE, "w") as f:
            json.dump(scores, f)
    except OSError:
        pass   # not critical if saving fails


def segment_width(i, total, bulges):
    """Thickness of body part i: thin tail, and a bump while swallowing"""
    width = SPACE_SIZE - 4

    # Tapered tail: the last TAIL_LENGTH parts shrink toward the tip
    from_tail = total - 1 - i
    if from_tail < TAIL_LENGTH:
        width *= 0.5 + 0.5 * (from_tail / TAIL_LENGTH)

    # Swallowing bump: the part (and its neighbors) swell a little
    extra = max((5 - 2.5 * abs(i - b) for b in bulges if abs(i - b) <= 1),
                default=0)

    return min(width + extra, SPACE_SIZE)


# ---------------------------------------------------------------------------
# Sound (generated in code, no extra files or libraries needed)
# ---------------------------------------------------------------------------
class Sound:
    RATE = 22050

    def __init__(self):
        self.enabled = True
        self.player = None
        self.files = {}
        self.procs = []
        try:
            self.folder = tempfile.mkdtemp(prefix="snake_sounds_")
            atexit.register(shutil.rmtree, self.folder, True)
            self.make("eat", [(660, 0.06), (880, 0.09)])
            self.make("golden", [(784, 0.07), (988, 0.07), (1319, 0.14)])
            self.make("slow", [(440, 0.10), (330, 0.16)])
            self.make("levelup", [(523, 0.09), (659, 0.09), (784, 0.09), (1047, 0.2)])
            self.make("die", [(400, 0.12), (300, 0.12), (200, 0.12), (120, 0.3)])
            self.make("click", [(900, 0.03)])
            self.player = self.find_player()
        except Exception:
            self.player = None   # no sound, but the game still works

    def make(self, name, notes):
        """Create a small .wav file from a list of (frequency, seconds)."""
        samples = []
        for freq, duration in notes:
            count = int(self.RATE * duration)
            for k in range(count):
                fade_in = min(1.0, k / (0.005 * self.RATE))
                fade_out = min(1.0, (count - k) / (0.03 * self.RATE))
                t = k / self.RATE
                value = (math.sin(2 * math.pi * freq * t)
                         + 0.3 * math.sin(4 * math.pi * freq * t))
                samples.append(0.3 * value * fade_in * fade_out)

        path = os.path.join(self.folder, name + ".wav")
        with wave.open(path, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(self.RATE)
            f.writeframes(b"".join(
                struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
                for v in samples))
        self.files[name] = path

    @staticmethod
    def find_player():
        """Pick a way to play .wav files on this system."""
        if sys.platform.startswith("win"):
            return ["winsound"]
        if sys.platform == "darwin":
            return ["afplay"]
        for command in (["paplay"], ["aplay", "-q"], ["play", "-q"]):
            if shutil.which(command[0]):
                return command
        return None

    def play(self, name):
        if not self.enabled or not self.player or name not in self.files:
            return
        try:
            if self.player[0] == "winsound":
                import winsound
                winsound.PlaySound(self.files[name],
                                   winsound.SND_FILENAME | winsound.SND_ASYNC)
            else:
                self.procs = [p for p in self.procs if p.poll() is None]
                self.procs.append(subprocess.Popen(
                    self.player + [self.files[name]],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Game objects
# ---------------------------------------------------------------------------
class Food:
    def __init__(self, kind, pos, born):
        self.kind = kind     # "apple", "golden" or "slow"
        self.pos = pos       # [x, y] of its grid cell
        self.born = born     # game time when it appeared


class SnakeGame:
    def __init__(self, window):
        self.window = window
        window.title("Snake Game")
        window.resizable(False, False)
        window.config(bg=HUD_BG)

        self.label = tk.Label(window, font=("consolas", 22), fg=TEXT_COLOR,
                              bg=HUD_BG, pady=8)
        self.label.pack()
        self.canvas = tk.Canvas(window, bg=HUD_BG, width=GAME_WIDTH,
                                height=GAME_HEIGHT, highlightthickness=0)
        self.canvas.pack()

        # Center the window on the screen
        window.update()
        pos_x = int((window.winfo_screenwidth() - window.winfo_width()) / 2)
        pos_y = int((window.winfo_screenheight() - window.winfo_height()) / 2)
        window.geometry("{}x{}+{}+{}".format(
            window.winfo_width(), window.winfo_height(), pos_x, pos_y))

        self.sound = Sound()
        self.high_scores = load_high_scores()

        # Menu settings
        self.difficulty_idx = 1
        self.skin_idx = 0
        self.wrap = False
        self.menu_row = 0

        # Game state (filled in by start_game)
        self.state = "menu"      # menu / playing / paused / dying / gameover
        self.theme_idx = MENU_THEME
        self.score = 0
        self.level = 1
        self.new_best = False
        self.body = []
        self.prev_body = []
        self.direction = "down"
        self.dir_queue = []
        self.bulges = []
        self.obstacles = []
        self.food = None
        self.special = None
        self.swallow = None
        self.particles = []
        self.banner = None
        self.slow_until = 0.0
        self.game_time = 0.0
        self.step_acc = 0.0
        self.dying_time = 0.0
        self.anim = 0.0          # always-running clock for animations

        # Slow floating dots for the menu background: (x, y, speed, size, phase)
        rng = random.Random(7)
        self.menu_dots = [(rng.uniform(0, GAME_WIDTH), rng.uniform(0, GAME_HEIGHT),
                           rng.uniform(8, 26), rng.uniform(1.2, 2.6),
                           rng.uniform(0, 6.28)) for _ in range(45)]

        window.bind("<KeyPress>", self.on_key)

        self.last_frame = clock()
        self.enter_menu()
        self.loop()

    # -- small helpers ------------------------------------------------------
    def score_key(self):
        name = DIFFICULTIES[self.difficulty_idx]["name"]
        return name + (" (wrap)" if self.wrap else "")

    def best_score(self):
        return self.high_scores.get(self.score_key(), 0)

    def foods(self):
        return [self.food] + ([self.special] if self.special else [])

    def shadow_color(self):
        return blend(THEMES[self.theme_idx]["c1"], "#000000", 0.55)

    def skin_color(self, i, total):
        """Color of body part i for the selected skin."""
        name, head, start, end = SKINS[self.skin_idx]
        if name == "Rainbow":
            hue = self.anim * 0.25 - i * 0.05
            if i == 0:
                return hsv_hex(hue, 0.45, 1.0)
            return hsv_hex(hue, 0.9, 1.0 - 0.4 * (i / max(total - 1, 1)))
        if i == 0:
            return head
        return blend(start, end, (i - 1) / max(total - 2, 1))

    def update_hud(self):
        if self.state == "menu":
            text = "Choose your settings"
        else:
            text = "Score: {}   Best: {}   Level: {}".format(
                self.score, self.best_score(), self.level)
        self.label.config(text=text)

    def current_interval(self):
        """Seconds between snake steps: faster with score, slower if slowed."""
        base = DIFFICULTIES[self.difficulty_idx]["interval"]
        ms = max(MIN_INTERVAL, base - SPEED_GAIN * self.score)
        if self.game_time < self.slow_until:
            ms *= SLOW_FACTOR
        return ms / 1000.0

    # -- menu ---------------------------------------------------------------
    def enter_menu(self):
        self.state = "menu"
        self.theme_idx = MENU_THEME
        self.particles = []
        self.canvas.delete("all")
        self.draw_background()
        self.draw_menu()
        self.update_hud()

    def draw_menu(self):
        """Static part of the menu: card, settings rows and START button."""
        c = self.canvas
        c.delete("ui")
        accent = self.accent_color()

        # Tagline and a small accent line under the title
        self.ui_text(350, 192, "Eat.  Grow.  Survive.", 14, "#6b7488", shadow=False)
        c.create_line(300, 168, 400, 168, fill=accent, width=3, capstyle=tk.ROUND,
                      tag="ui")

        # Settings card
        self.rounded_rect(120, 300, 580, 602, 18, fill="#151822",
                          outline="#2a2f3d", width=2)

        rows = [
            ("Difficulty", DIFFICULTIES[self.difficulty_idx]["name"]),
            ("Snake color", SKINS[self.skin_idx][0]),
            ("Walls", "Wrap around" if self.wrap else "Solid"),
            ("Sound", "On" if self.sound.enabled else "Off"),
        ]
        for n, (name, value) in enumerate(rows):
            y = 344 + n * 50
            selected = (n == self.menu_row)
            if selected:
                self.rounded_rect(138, y - 20, 562, y + 20, 10, fill="#222839",
                                  outline="")
                c.create_rectangle(138, y - 12, 142, y + 12, fill=accent,
                                   outline="", tag="ui")
            self.ui_text(162, y, name, 16, "#FFFFFF" if selected else "#9aa3b5",
                         anchor="w", shadow=False)
            shown = "<  {}  >".format(value) if selected else value
            self.ui_text(540, y, shown, 16, accent if selected else "#cfd6e4",
                         anchor="e", shadow=False)

            # Little color swatches next to the skin name
            if n == 1:
                name_, head, start_c, end_c = SKINS[self.skin_idx]
                dots = ["#FF5C5C", "#FFC24B", "#5CFF8A", "#5CC8FF"] \
                    if name_ == "Rainbow" else [head, start_c, end_c]
                for k, color in enumerate(dots):
                    x = 310 + k * 18
                    c.create_oval(x - 6, y - 6, x + 6, y + 6, fill=color,
                                  outline="", tag="ui")

        # START button
        selected = (self.menu_row == len(rows))
        self.rounded_rect(240, 528, 460, 574, 23,
                          fill=accent if selected else "#151822",
                          outline=accent, width=2)
        self.ui_text(350, 551, "START", 20, "#0b0e14" if selected else accent,
                     bold=True, shadow=False)

        # Best score + controls
        best = self.best_score()
        mode = DIFFICULTIES[self.difficulty_idx]["name"] + \
            (", wrap" if self.wrap else "")
        self.ui_text(350, 630, "Best score ({}): {}".format(mode, best), 13,
                     "#6b7488", shadow=False)
        self.ui_text(350, 668,
                     "Arrows/WASD move   Space pause   M sound   Esc menu",
                     11, "#4d5568", shadow=False)

    def menu_key(self, key):
        rows = 5   # 4 settings + the START row
        if key in ("up", "w"):
            self.menu_row = (self.menu_row - 1) % rows
        elif key in ("down", "s"):
            self.menu_row = (self.menu_row + 1) % rows
        elif key in ("left", "a", "right", "d"):
            step = -1 if key in ("left", "a") else 1
            if self.menu_row == 0:
                self.difficulty_idx = (self.difficulty_idx + step) % len(DIFFICULTIES)
            elif self.menu_row == 1:
                self.skin_idx = (self.skin_idx + step) % len(SKINS)
            elif self.menu_row == 2:
                self.wrap = not self.wrap
            elif self.menu_row == 3:
                self.sound.enabled = not self.sound.enabled
        elif key in ("return", "kp_enter", "space"):
            self.sound.play("click")
            self.start_game()
            return
        else:
            return
        self.sound.play("click")
        self.draw_menu()

    # -- starting a game ----------------------------------------------------
    def start_game(self):
        self.state = "playing"
        self.level = 1
        self.theme_idx = 0
        self.score = 0
        self.new_best = False
        self.game_time = 0.0
        self.step_acc = -START_DELAY    # short pause before the first move
        self.direction = "down"
        self.dir_queue = []
        self.bulges = []
        self.obstacles = []
        self.special = None
        self.swallow = None
        self.particles = []
        self.banner = None
        self.slow_until = 0.0

        # Start in the middle of the board, body extending upward
        start_x = (COLS // 2) * SPACE_SIZE
        start_y = (ROWS // 2) * SPACE_SIZE
        self.body = [[start_x, start_y - i * SPACE_SIZE] for i in range(BODY_PARTS)]
        self.prev_body = [p[:] for p in self.body]

        self.food = self.new_food("apple")
        self.canvas.delete("all")
        self.draw_background()
        self.place_obstacles()
        self.update_hud()

    def random_free_cell(self, head_radius=0):
        """A random grid cell that nothing occupies (None if the board is full)."""
        occupied = {tuple(p) for p in self.body}
        occupied |= {tuple(o) for o in self.obstacles}
        for f in (self.food, self.special):
            if f:
                occupied.add(tuple(f.pos))

        head_col = self.body[0][0] // SPACE_SIZE
        head_row = self.body[0][1] // SPACE_SIZE
        for _ in range(500):
            col = random.randrange(COLS)
            row = random.randrange(ROWS)
            if (col * SPACE_SIZE, row * SPACE_SIZE) in occupied:
                continue
            if head_radius and max(abs(col - head_col), abs(row - head_row)) <= head_radius:
                continue
            return [col * SPACE_SIZE, row * SPACE_SIZE]
        return None

    def new_food(self, kind):
        pos = self.random_free_cell() or [-100, -100]   # off-screen if board is full
        return Food(kind, pos, self.game_time)

    def place_obstacles(self, puff=False):
        """Add stones until we have the right number for this level."""
        d = DIFFICULTIES[self.difficulty_idx]
        target = min(d["obstacle_max"],
                     d["obstacle_start"] + (self.level - 1) * d["obstacle_step"])
        while len(self.obstacles) < target:
            cell = self.random_free_cell(head_radius=5)   # keep the area near the head clear
            if cell is None:
                break
            self.obstacles.append(cell)
            if puff:
                self.burst(cell[0] + SPACE_SIZE / 2, cell[1] + SPACE_SIZE / 2,
                           ["#9a9a9a", "#c0c0c0"], 10, 90, 0.5, 3)
        self.draw_obstacles()

    # -- input --------------------------------------------------------------
    def on_key(self, event):
        key = event.keysym.lower()

        if key == "m":
            self.sound.enabled = not self.sound.enabled
            if self.state == "menu":
                self.draw_menu()
            return

        if self.state == "menu":
            self.menu_key(key)
        elif self.state == "playing":
            if key in KEY_DIRECTIONS:
                self.turn(KEY_DIRECTIONS[key])
            elif key in ("space", "p"):
                self.pause()
            elif key == "escape":
                self.enter_menu()
        elif self.state == "paused":
            if key in ("space", "p"):
                self.resume()
            elif key == "r":
                self.start_game()
            elif key == "escape":
                self.enter_menu()
        elif self.state == "gameover":
            if key in ("r", "return", "kp_enter", "space"):
                self.start_game()
            elif key == "escape":
                self.enter_menu()
        elif self.state == "dying":
            if key == "escape":
                self.enter_menu()

    def turn(self, new_direction):
        """Queue a turn. Up to 2 turns are remembered, so quick key presses
        are never lost, and the snake can never reverse onto itself."""
        reference = self.dir_queue[-1] if self.dir_queue else self.direction
        if new_direction in (reference, OPPOSITE[reference]):
            return
        if len(self.dir_queue) < 2:
            self.dir_queue.append(new_direction)

    def pause(self):
        self.state = "paused"
        c = self.canvas
        c.delete("ui")
        c.create_rectangle(0, 0, GAME_WIDTH, GAME_HEIGHT, fill="black",
                           stipple="gray50", outline="", tag="ui")
        self.ui_text(350, 320, "PAUSED", 56, TEXT_COLOR, bold=True)
        self.ui_text(350, 385, "Space: resume   R: restart   Esc: menu", 16, "#CCCCCC")

    def resume(self):
        self.state = "playing"
        self.canvas.delete("ui")

    # -- main loop ----------------------------------------------------------
    def loop(self):
        now = clock()
        dt = min(now - self.last_frame, 0.1)   # avoid huge jumps after a freeze
        self.last_frame = now
        self.update(dt)
        self.render()
        self.window.after(FRAME_MS, self.loop)

    def update(self, dt):
        self.anim += dt

        if self.state == "playing":
            self.game_time += dt
            self.step_acc += dt
            interval = self.current_interval()
            if self.step_acc >= interval:
                self.step_acc -= interval
                if self.step_acc > interval:   # we fell far behind: don't rush
                    self.step_acc = 0.0
                self.step()

            # Special food disappears after a few seconds
            if self.state == "playing" and self.special:
                life = FOOD_INFO[self.special.kind]["life"]
                if self.game_time - self.special.born >= life:
                    pos = self.special.pos
                    self.burst(pos[0] + SPACE_SIZE / 2, pos[1] + SPACE_SIZE / 2,
                               ["#AAAAAA", "#DDDDDD"], 8, 70, 0.4, 2)
                    self.special = None

        elif self.state == "dying":
            self.dying_time += dt
            if self.dying_time >= DYING_TIME:
                self.show_gameover()

        if self.state != "paused":
            self.update_particles(dt)

    def step(self):
        """Move the snake one cell (this is the 'game tick')."""
        if self.dir_queue:
            self.direction = self.dir_queue.pop(0)

        dx, dy = DIRECTIONS[self.direction]
        head_x, head_y = self.body[0]
        new_x = head_x + dx * SPACE_SIZE
        new_y = head_y + dy * SPACE_SIZE
        if self.wrap:
            new_x %= GAME_WIDTH
            new_y %= GAME_HEIGHT

        # Remember where everything was (used for the smooth sliding)
        self.prev_body = [p[:] for p in self.body]
        self.body.insert(0, [new_x, new_y])
        self.bulges = [b + 1 for b in self.bulges]
        self.swallow = None

        eaten = None
        for f in self.foods():
            if f.pos == [new_x, new_y]:
                eaten = f

        if eaten:
            self.eat(eaten)          # keep the tail: the snake grows
        else:
            self.body.pop()          # normal move: drop the tail

        # Drop swallowing bumps that reached the tail
        self.bulges = [b for b in self.bulges if b < len(self.body) - 1]

        if self.hit_something():
            self.die()

    def eat(self, food):
        info = FOOD_INFO[food.kind]
        self.score += info["points"]
        self.swallow = food
        self.bulges.append(0)

        # Best score
        key = self.score_key()
        if self.score > self.high_scores.get(key, 0):
            self.high_scores[key] = self.score
            self.new_best = True

        # Sparks
        center_x = food.pos[0] + SPACE_SIZE / 2
        center_y = food.pos[1] + SPACE_SIZE / 2
        many = 24 if food.kind == "golden" else 14
        self.burst(center_x, center_y, [info["body"], info["spark"], "#FFFFFF"],
                   many, 150, 0.5, 3)

        # Effects and sounds
        if food.kind == "slow":
            self.slow_until = self.game_time + SLOW_DURATION
            self.sound.play("slow")
        elif food.kind == "golden":
            self.sound.play("golden")
        else:
            self.sound.play("eat")

        # Replace the eaten food
        if food is self.food:
            self.food = self.new_food("apple")
        else:
            self.special = None

        # Sometimes a special food shows up
        if food.kind == "apple" and self.special is None \
                and random.random() < SPECIAL_CHANCE:
            self.special = self.new_food(random.choices(["golden", "slow"], [0.6, 0.4])[0])

        # Level up
        new_level = 1 + self.score // LEVEL_EVERY
        if new_level > self.level:
            self.level = new_level
            self.theme_idx = (new_level - 1) % len(THEMES)
            self.draw_background()
            self.place_obstacles(puff=True)
            self.banner = ("LEVEL {}".format(new_level), self.game_time + 1.8)
            self.sound.play("levelup")

        self.update_hud()

    def hit_something(self):
        """True if the head hit a wall, a stone, or the snake's own body."""
        x, y = self.body[0]
        if not self.wrap and (x < 0 or x >= GAME_WIDTH or y < 0 or y >= GAME_HEIGHT):
            return True
        if [x, y] in self.obstacles:
            return True
        return [x, y] in self.body[1:]

    def die(self):
        self.state = "dying"
        self.dying_time = 0.0
        self.dir_queue = []
        self.swallow = None
        save_high_scores(self.high_scores)
        self.sound.play("die")

        # The snake explodes into particles
        half = SPACE_SIZE / 2
        total = len(self.body)
        for i, (x, y) in enumerate(self.body):
            px = min(max(x + half, 0), GAME_WIDTH)
            py = min(max(y + half, 0), GAME_HEIGHT)
            self.burst(px, py, [self.skin_color(i, total)], 3, 170, 0.9, 4)
        hx = min(max(self.body[0][0] + half, 0), GAME_WIDTH)
        hy = min(max(self.body[0][1] + half, 0), GAME_HEIGHT)
        self.burst(hx, hy, ["#FFFFFF", "#FFE066"], 20, 230, 0.8, 3)

    def show_gameover(self):
        self.state = "gameover"
        c = self.canvas
        c.delete("ui")
        c.create_rectangle(0, 0, GAME_WIDTH, GAME_HEIGHT, fill="black",
                           stipple="gray50", outline="", tag="ui")
        self.ui_text(350, 270, "GAME OVER", 56, "#FF3B3B", bold=True)
        self.ui_text(350, 345, "Score: {}".format(self.score), 28, TEXT_COLOR)
        if self.new_best:
            self.ui_text(350, 392, "New best score!", 20, "#FFE066")
        else:
            self.ui_text(350, 392, "Best: {}".format(self.best_score()), 20, "#AAAAAA")
        self.ui_text(350, 450, "R / Enter: play again", 18, TEXT_COLOR)
        self.ui_text(350, 482, "Esc: menu", 18, "#CCCCCC")

    # -- particles ----------------------------------------------------------
    def burst(self, x, y, colors, count, speed, life, size):
        """Create a burst of small particles."""
        for _ in range(count):
            angle = random.uniform(0, 2 * math.pi)
            v = random.uniform(0.3, 1.0) * speed
            lifetime = life * random.uniform(0.6, 1.0)
            self.particles.append([x, y, math.cos(angle) * v, math.sin(angle) * v,
                                   lifetime, lifetime, random.choice(colors),
                                   size * random.uniform(0.6, 1.2)])
        self.particles = self.particles[-MAX_PARTICLES:]

    def update_particles(self, dt):
        alive = []
        for p in self.particles:
            p[4] -= dt
            if p[4] > 0:
                p[0] += p[2] * dt
                p[1] += p[3] * dt
                drag = max(0.0, 1 - 2.5 * dt)
                p[2] *= drag
                p[3] *= drag
                alive.append(p)
        self.particles = alive

    def draw_particles(self):
        bg = THEMES[self.theme_idx]["c1"]
        for x, y, _, _, life, max_life, color, size in self.particles:
            frac = life / max_life
            r = size * (0.3 + 0.7 * frac)
            self.canvas.create_oval(x - r, y - r, x + r, y + r,
                                    fill=blend(color, bg, 1 - frac),
                                    outline="", tag="dyn")

    # -- drawing: static layers --------------------------------------------
    def rounded_rect(self, x1, y1, x2, y2, r, **options):
        """Rectangle with rounded corners (on the 'ui' layer)."""
        points = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
                  x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
                  x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.canvas.create_polygon(points, smooth=True, tag="ui", **options)

    def accent_color(self):
        """Main color of the selected snake skin (used by the menu)."""
        name, head, _, _ = SKINS[self.skin_idx]
        return "#B388FF" if name == "Rainbow" else head

    def ui_text(self, x, y, text, size, color, anchor="center", bold=False,
                shadow=True):
        """Text (with an optional small dark shadow) on the 'ui' layer."""
        font = ("consolas", size, "bold") if bold else ("consolas", size)
        if shadow:
            self.canvas.create_text(x + 2, y + 2, text=text, font=font,
                                    fill="#000000", anchor=anchor, tag="ui")
        self.canvas.create_text(x, y, text=text, font=font, fill=color,
                                anchor=anchor, tag="ui")

    def draw_background(self):
        """Checkerboard floor + decorations for the current theme."""
        c = self.canvas
        c.delete("bg")
        theme = THEMES[self.theme_idx]
        s = SPACE_SIZE

        for row in range(ROWS):
            for col in range(COLS):
                color = theme["c1"] if (row + col) % 2 == 0 else theme["c2"]
                c.create_rectangle(col * s, row * s, (col + 1) * s, (row + 1) * s,
                                   fill=color, outline="", tag="bg")

        # Thin grid lines
        if theme["grid"]:
            for i in range(0, GAME_WIDTH + 1, s):
                c.create_line(i, 0, i, GAME_HEIGHT, fill=theme["grid"], tag="bg")
            for j in range(0, GAME_HEIGHT + 1, s):
                c.create_line(0, j, GAME_WIDTH, j, fill=theme["grid"], tag="bg")

        # Dim stars (same stars every time for the same theme)
        if theme["deco"] == "stars":
            rng = random.Random(self.theme_idx + 1)
            for _ in range(60):
                x = rng.uniform(0, GAME_WIDTH)
                y = rng.uniform(0, GAME_HEIGHT)
                r = rng.choice([0.8, 1.1, 1.5])
                c.create_oval(x - r, y - r, x + r, y + r,
                              fill=rng.choice(["#3a4670", "#4a5a8c", "#5a6a99"]),
                              outline="", tag="bg")

        c.tag_lower("bg")   # keep the floor underneath everything

    def draw_obstacles(self):
        """Draw the stones (they only change when a new one appears)."""
        c = self.canvas
        c.delete("obstacle")
        s = SPACE_SIZE
        shadow = self.shadow_color()
        for x, y in self.obstacles:
            c.create_rectangle(x + 3, y + 4, x + s + 1, y + s + 2,
                               fill=shadow, outline="", tag="obstacle")
            c.create_rectangle(x + 1, y + 1, x + s - 2, y + s - 2,
                               fill="#7d7d7d", outline="#4b4b4b", width=2,
                               tag="obstacle")
            c.create_rectangle(x + 5, y + 5, x + s - 10, y + s - 10,
                               fill="#9c9c9c", outline="", tag="obstacle")

    # -- drawing: every frame ----------------------------------------------
    def render(self):
        c = self.canvas
        c.delete("dyn")

        if self.state == "menu":
            self.render_menu_preview()
        else:
            self.render_game()
            try:
                c.tag_raise("ui")   # pause / game over screens stay on top
            except tk.TclError:
                pass

    def render_menu_preview(self):
        """Animated menu: floating dots, big title, and a snake chasing an apple."""
        c = self.canvas
        bg = THEMES[self.theme_idx]["c1"]

        # Floating dots in the background
        for x, y, speed, size, phase in self.menu_dots:
            py = (y - self.anim * speed) % GAME_HEIGHT
            px = x + math.sin(self.anim * 0.5 + phase) * 10
            color = blend("#4a546e", bg, 0.5 + 0.4 * math.sin(self.anim * 1.5 + phase))
            c.create_oval(px - size, py - size, px + size, py + size,
                          fill=color, outline="", tag="dyn")

        # Snake chasing an apple across the screen
        head_x = (self.anim * 90) % 1000 - 60
        base_y = 250
        centers = [(head_x - i * 18, base_y + math.sin(self.anim * 4 - i * 0.5) * 10)
                   for i in range(14)]
        apple_x = head_x + 95
        apple = Food("apple", [apple_x - SPACE_SIZE / 2, base_y - SPACE_SIZE / 2],
                     self.game_time - 10)
        self.draw_food(apple)
        self.draw_snake(centers, (1, 0), [])

        # Title: each letter has its own color and bobs a little
        for i, letter in enumerate("SNAKE"):
            x = 350 + (i - 2) * 60
            y = 112 + math.sin(self.anim * 2.5 + i * 0.7) * 6
            if SKINS[self.skin_idx][0] == "Rainbow":
                color = hsv_hex(self.anim * 0.25 - i * 0.08, 0.75, 1.0)
            else:
                color = blend(SKINS[self.skin_idx][1], SKINS[self.skin_idx][2], i / 4)
            font = ("consolas", 66, "bold")
            c.create_text(x + 3, y + 4, text=letter, font=font, fill="#05070b", tag="dyn")
            c.create_text(x, y, text=letter, font=font, fill=color, tag="dyn")

    def blend_t(self):
        """How far (0 to 1) the snake has slid toward its next cell."""
        if self.state in ("playing", "paused"):
            return max(0.0, min(1.0, self.step_acc / self.current_interval()))
        return 1.0

    def display_positions(self, t):
        """Positions between the previous and current cells (smooth motion)."""
        result = []
        for i, new in enumerate(self.body):
            old = self.prev_body[i] if i < len(self.prev_body) else new
            if abs(new[0] - old[0]) > SPACE_SIZE * 1.5 \
                    or abs(new[1] - old[1]) > SPACE_SIZE * 1.5:
                result.append((new[0], new[1]))    # wrapped around the edge: jump
            else:
                result.append((old[0] + (new[0] - old[0]) * t,
                               old[1] + (new[1] - old[1]) * t))
        return result

    def render_game(self):
        c = self.canvas
        t = self.blend_t()

        for f in self.foods():
            self.draw_food(f)
        if self.swallow and self.state in ("playing", "paused"):
            self.draw_food(self.swallow, scale=1 - t)   # shrinks as the head arrives

        snake_visible = self.state in ("playing", "paused") or \
            (self.state == "dying" and self.dying_time < SNAKE_BLINK_TIME)
        if snake_visible:
            half = SPACE_SIZE / 2
            centers = [(x + half, y + half) for x, y in self.display_positions(t)]
            flash = self.state == "dying" and int(self.dying_time * 14) % 2 == 0
            self.draw_snake(centers, DIRECTIONS[self.direction], self.bulges, flash)

        self.draw_particles()

        # Level banner
        if self.banner and self.game_time < self.banner[1]:
            self.ui_text_dyn(350, 90, self.banner[0], 44, "#FFE066")
        # Slow effect indicator
        if self.state in ("playing", "paused") and self.game_time < self.slow_until:
            c.create_text(12, 10, anchor="nw", fill="#7FD0FF", tag="dyn",
                          font=("consolas", 16, "bold"),
                          text="SLOW {:.1f}s".format(self.slow_until - self.game_time))

    def ui_text_dyn(self, x, y, text, size, color):
        """Big text drawn on the moving layer (with a shadow)."""
        font = ("consolas", size, "bold")
        self.canvas.create_text(x + 2, y + 2, text=text, font=font,
                                fill="#000000", tag="dyn")
        self.canvas.create_text(x, y, text=text, font=font, fill=color, tag="dyn")

    @staticmethod
    def link_pairs(p1, p2):
        """Line(s) joining two body parts. When the snake wraps around the
        screen edge the line is drawn on both sides instead of across."""
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        ax = -GAME_WIDTH if dx > GAME_WIDTH / 2 else (GAME_WIDTH if dx < -GAME_WIDTH / 2 else 0)
        ay = -GAME_HEIGHT if dy > GAME_HEIGHT / 2 else (GAME_HEIGHT if dy < -GAME_HEIGHT / 2 else 0)
        if ax == 0 and ay == 0:
            return [(p1, p2)]
        return [(p1, (p2[0] + ax, p2[1] + ay)),
                ((p1[0] - ax, p1[1] - ay), p2)]

    def draw_snake(self, centers, heading, bulges, flash=False):
        """Shadow, rounded body with pattern, then head, eyes, tongue."""
        c = self.canvas
        s = SPACE_SIZE
        half = s / 2
        total = len(centers)
        shadow = self.shadow_color()

        widths = [segment_width(i, total, bulges) for i in range(total)]
        colors = [self.skin_color(i, total) for i in range(total)]
        if flash:
            colors = [blend(col, "#FF2020", 0.6) for col in colors]

        # Lines between neighboring parts, from tail to head
        order = list(range(total - 1, 0, -1))
        links = {i: self.link_pairs(centers[i], centers[i - 1]) for i in order}

        # 1) Shadow
        for i in order:
            for a, b in links[i]:
                c.create_line(a[0] + SHADOW_OFFSET, a[1] + SHADOW_OFFSET,
                              b[0] + SHADOW_OFFSET, b[1] + SHADOW_OFFSET,
                              width=widths[i], fill=shadow,
                              capstyle=tk.ROUND, tag="dyn")

        # 2) Dark outline (so the snake stands out on every background)
        for i in order:
            outline = blend(colors[i], "#000000", 0.55)
            for a, b in links[i]:
                c.create_line(a[0], a[1], b[0], b[1], width=widths[i] + 3,
                              fill=outline, capstyle=tk.ROUND, tag="dyn")

        # 3) Body + skin pattern
        for i in order:
            for a, b in links[i]:
                c.create_line(a[0], a[1], b[0], b[1], width=widths[i],
                              fill=colors[i], capstyle=tk.ROUND, tag="dyn")
            if i % 2 == 0 and i < total - 1:       # darker dot on every 2nd part
                r = widths[i] * 0.2
                x, y = centers[i]
                c.create_oval(x - r, y - r, x + r, y + r,
                              fill=blend(colors[i], "#000000", 0.35),
                              outline="", tag="dyn")

        # 4) Head
        hx, hy = centers[0]
        fx, fy = heading            # forward direction
        sx, sy = -fy, fx            # sideways direction

        # Tongue: flicks in and out
        if int(self.anim * 8) % 8 < 3:
            tip_x, tip_y = hx + fx * 0.85 * s, hy + fy * 0.85 * s
            c.create_line(hx + fx * 0.4 * s, hy + fy * 0.4 * s, tip_x, tip_y,
                          fill="#FF3B3B", width=2, tag="dyn")
            for side in (-1, 1):
                c.create_line(tip_x, tip_y,
                              tip_x + fx * 0.2 * s + sx * side * 0.2 * s,
                              tip_y + fy * 0.2 * s + sy * side * 0.2 * s,
                              fill="#FF3B3B", width=2, tag="dyn")

        # Head shape (a bit bigger than the body)
        r = half + 1.5
        c.create_oval(hx + fx - r, hy + fy - r, hx + fx + r, hy + fy + r,
                      fill=colors[0], outline=blend(colors[0], "#000000", 0.4),
                      width=1, tag="dyn")

        # Eyes look in the moving direction
        for side in (-1, 1):
            ex = hx + fx * 0.15 * s + sx * side * 0.25 * s
            ey = hy + fy * 0.15 * s + sy * side * 0.25 * s
            er = s * 0.17
            c.create_oval(ex - er, ey - er, ex + er, ey + er,
                          fill="#FFFFFF", outline="#222222", tag="dyn")
            px, py = ex + fx * 0.06 * s, ey + fy * 0.06 * s
            pr = s * 0.09
            c.create_oval(px - pr, py - pr, px + pr, py + pr,
                          fill="#000000", outline="", tag="dyn")

    def draw_food(self, food, scale=None):
        """Apple / golden apple / blue berry with shadow and shine."""
        c = self.canvas
        info = FOOD_INFO[food.kind]
        age = self.game_time - food.born
        life = info["life"]
        remaining = (life - age) if life else None

        if scale is None:
            scale = min(1.0, age / 0.2)            # pops in when it appears
            if remaining is not None and remaining < 2.0 \
                    and int(self.anim * 6) % 2 == 0:
                return                            # blinks before disappearing
        if scale < 0.05:
            return

        cx = food.pos[0] + SPACE_SIZE / 2
        cy = food.pos[1] + SPACE_SIZE / 2
        s = SPACE_SIZE * scale

        # Shadow, body, shine, leaf
        c.create_oval(cx - 0.40 * s, cy + 0.28 * s, cx + 0.45 * s, cy + 0.55 * s,
                      fill=self.shadow_color(), outline="", tag="dyn")
        c.create_oval(cx - 0.44 * s, cy - 0.34 * s, cx + 0.44 * s, cy + 0.46 * s,
                      fill=info["body"], outline="", tag="dyn")
        c.create_oval(cx - 0.26 * s, cy - 0.20 * s, cx - 0.09 * s, cy - 0.02 * s,
                      fill="#FFFFFF", outline="", tag="dyn")
        c.create_oval(cx + 0.02 * s, cy - 0.52 * s, cx + 0.32 * s, cy - 0.22 * s,
                      fill=info["leaf"], outline="", tag="dyn")

        # Golden apple twinkles
        if food.kind == "golden":
            twinkle = (math.sin(self.anim * 9) + 1) / 2
            r = s * (0.25 + 0.25 * twinkle)
            sx, sy = cx + 0.38 * s, cy - 0.38 * s
            c.create_line(sx - r, sy, sx + r, sy, fill="#FFFFFF", width=2, tag="dyn")
            c.create_line(sx, sy - r, sx, sy + r, fill="#FFFFFF", width=2, tag="dyn")

        # Timer ring for special food (it shrinks as time runs out)
        if remaining is not None and scale >= 1.0:
            frac = max(0.0, min(remaining / life, 0.999))
            ring = SPACE_SIZE * 0.62
            c.create_arc(cx - ring, cy - ring, cx + ring, cy + ring,
                         start=90, extent=360 * frac, style=tk.ARC,
                         outline=info["body"], width=2, tag="dyn")


def main():
    window = tk.Tk()
    SnakeGame(window)
    window.mainloop()


if __name__ == "__main__":
    main()