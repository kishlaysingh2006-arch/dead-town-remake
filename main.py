"""
main.py - Foundational Game Loop for a 2D Top-Down Survival Game
=================================================================
This file establishes the core architecture of the game:
  - Pygame initialization and window creation
  - The main game loop (Event -> Update -> Render)
  - Delta Time (dt) calculation for frame-rate independent logic

What is Delta Time?
-------------------
Delta Time (dt) is the time (in seconds) that elapsed since the last frame.
Without dt, game logic tied to the loop would run faster on a powerful machine
(many frames/sec) and slower on a weak one (few frames/sec).

By multiplying any per-frame change (e.g., position, timer) by dt, we express
it as "units per second" instead of "units per frame", making the game behave
identically regardless of the hardware's frame rate.

Example:
  speed = 200  # pixels per second
  # BAD  (frame-rate dependent):  x += speed
  # GOOD (frame-rate independent): x += speed * dt

Step 2 additions
----------------
  - Player class (player.py) — WASD movement, Vector2, normalization, dt

Step 3 additions
----------------
  - World class (world.py) — static AABB geometry, warehouse obstacle map
  - Player upgraded with pygame.Rect hitbox centred on position vector

Step 4 additions
----------------
  - Axis-separated AABB collision resolution (sliding wall movement)
  - player.update() now accepts obstacle list from world.all_rects
"""

import sys
import pygame

from player import Player
from world  import World          # static geometry / collision map


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
# Defining these once at the top keeps magic numbers out of the logic and
# makes future tweaks (resolution, title, target FPS) easy to find.

SCREEN_WIDTH  = 800          # Horizontal resolution in pixels
SCREEN_HEIGHT = 600          # Vertical resolution in pixels
WINDOW_TITLE  = "2D Top-Down Survival"  # Text shown in the OS title bar

# Target frames per second.
# pygame's Clock.tick(FPS) will insert a small sleep each frame to cap the
# loop at this rate, preventing the CPU from spinning at 100 % unnecessarily.
# dt still handles any deviation from this target.
TARGET_FPS = 60

# Background colour expressed as an (R, G, B) tuple.
# A dark grey (30, 30, 30) is easy on the eyes and provides good contrast
# for bright game sprites later.
BG_COLOR = (30, 30, 30)


# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------
# pygame.init() starts every Pygame sub-system (display, sound, input, etc.).
# It must be called before any other Pygame function.
pygame.init()

# Create the main display surface.
# pygame.display.set_mode() returns a Surface object that represents the
# window's drawing canvas. All rendering targets this surface.
screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))

# Set the window title that appears in the OS task-bar / title-bar.
pygame.display.set_caption(WINDOW_TITLE)

# ---------------------------------------------------------------------------
# Clock – the heartbeat of the game loop
# ---------------------------------------------------------------------------
# pygame.time.Clock tracks real-world elapsed time between frames.
# We use it for two purposes:
#   1. clock.tick(TARGET_FPS) → caps the loop and returns milliseconds elapsed
#   2. Converting those milliseconds to seconds gives us our delta time (dt)
clock = pygame.time.Clock()


# ---------------------------------------------------------------------------
# Game State
# ---------------------------------------------------------------------------
running = True

# Build the static world geometry.
# Passing screen dimensions lets World construct its boundary walls without
# hard-coding 800/600 in two different files.
world = World(SCREEN_WIDTH, SCREEN_HEIGHT)

# Spawn player at screen centre.
player = Player(SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2)


# ---------------------------------------------------------------------------
# Main Game Loop
# ---------------------------------------------------------------------------
# The loop repeats until `running` is set to False (e.g., the user closes
# the window). Each iteration = one frame, consisting of three phases:
#
#   1. EVENT HANDLING  – Read what the player (or OS) did since last frame.
#   2. STATE UPDATE    – Advance the game world by dt seconds.
#   3. RENDER          – Draw the current state to the screen.

while running:

    # -----------------------------------------------------------------------
    # Delta Time Calculation
    # -----------------------------------------------------------------------
    # clock.tick(TARGET_FPS) does two things:
    #   a) Sleeps just long enough to keep the loop near TARGET_FPS.
    #   b) Returns the number of milliseconds that actually passed since the
    #      previous call (real elapsed time, not the target interval).
    #
    # We divide by 1000 to convert milliseconds → seconds.
    # `dt` is now "how many seconds this frame took to render".
    #
    # Why cap at 0.05 s (≈ 20 FPS minimum)?
    # If the window is dragged, the OS pauses rendering and dt can spike to
    # several seconds. Without the cap, objects would teleport huge distances
    # during that single stutter frame. 0.05 s is a safe upper bound.
    raw_ms = clock.tick(TARGET_FPS)          # milliseconds since last frame
    dt     = min(raw_ms / 1000.0, 0.05)      # seconds, capped at 0.05

    # -----------------------------------------------------------------------
    # PHASE 1 – Event Handling
    # -----------------------------------------------------------------------
    # pygame.event.get() returns a list of all OS/input events queued since
    # the last frame (key presses, mouse clicks, window close, etc.).
    # Processing this list every frame keeps the queue drained; if we skip it,
    # the OS may mark the window as "not responding".
    for event in pygame.event.get():

        # The QUIT event fires when the player clicks the window's ✕ button
        # or presses Alt+F4. Setting `running = False` exits the loop cleanly
        # rather than force-killing the process.
        if event.type == pygame.QUIT:
            running = False

        # Pressing Escape is a common convention for quitting during development.
        # We check event.type first (only KEY events have a .key attribute).
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                running = False

    # -----------------------------------------------------------------------
    # PHASE 2 – State Update
    # -----------------------------------------------------------------------
    # Pass dt into every entity that moves or has time-dependent behaviour.
    # Each entity is responsible for reading input and updating itself;
    # main.py just orchestrates the call order.
    #
    # player.update(dt, obstacles) internally:
    #   1. Reads WASD keys
    #   2. Normalizes direction vector
    #   3. X-axis move → collision test → snap if hit
    #   4. Y-axis move → collision test → snap if hit
    #   5. Updates aim angle toward mouse
    player.update(dt, world.all_rects)

    # -----------------------------------------------------------------------
    # PHASE 3 – Render
    # -----------------------------------------------------------------------
    # Rendering always starts by clearing last frame's image.
    # screen.fill() paints every pixel with BG_COLOR, erasing stale drawings.
    # Skipping this step causes a "motion blur" ghost trail effect because old
    # frames accumulate on the surface.
    screen.fill(BG_COLOR)

    # Draw order matters — things drawn later appear on top.
    # 1. World geometry (walls + obstacles) — the static background layer.
    # 2. Player — always rendered on top of the environment.
    world.draw(screen)
    player.draw(screen)

    # pygame uses double-buffering:
    # - The surface we've been drawing on is the "back buffer" (invisible).
    # - pygame.display.flip() swaps it with the "front buffer" (what's shown).
    # This prevents the player from seeing a half-drawn frame (screen tearing).
    pygame.display.flip()

# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------
# Once the loop exits, release all Pygame resources (display, audio, etc.)
# and then exit the Python process with a clean return code (0 = success).
pygame.quit()
sys.exit()
