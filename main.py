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

Step 5 additions
----------------
  - Bullet class (bullet.py) — cos/sin velocity vector, dt movement, culling
  - Left-click spawns a bullet from the barrel tip at player.angle
  - bullets list managed each frame: update → cull dead → draw

Step 6 additions
----------------
  - bullet.check_collisions(world.all_rects) — obstacle hit detection
  - Bullets die on wall/obstacle contact (alive flag → list comprehension cull)
  - Deep GC / iterator-invalidation education in bullet.py module docstring

Step 7 additions
----------------
  - Bullet.rect — persistent hitbox synced to pos every frame in update()
  - spawn_zombies() — random edge spawning, 5–10 zombies at startup
  - Combat collision: bullet.rect vs zombie.rect, backward-index pop() pattern
  - zombie.alive flag mirrors Bullet lifecycle for clean dual-list culling

Step 8 additions
----------------
  - GameClock class (game_clock.py) — four-phase day/night state machine
  - darkness_surface — full-screen overlay whose alpha tracks GameClock
  - Debug HUD: current phase label rendered with pygame.font each frame

Step 9 additions
----------------
  - darkness_surface rebuilt as a plain (non-SRCALPHA) surface with colorkey
  - Player light source: circle "punched" through darkness via colorkey trick
  - LIGHT_RADIUS constant controls the visible radius around the player
  - Soft gradient ring drawn between full-light and full-dark for smooth falloff
"""

import sys
import math
import random
import pygame

from player import Player, BARREL_LENGTH as PLAYER_BARREL_LENGTH
from world  import World
from bullet import Bullet         # projectile fired by the player
from zombie import Zombie         # enemy entity with Seek AI
from game_clock import GameClock  # day/night cycle state machine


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
# Lighting constants
# ---------------------------------------------------------------------------

# Radius of the fully transparent "light pool" around the player, in pixels.
# Everything inside this circle is fully visible regardless of darkness_alpha.
# Tune this to make the game feel more or less claustrophobic at night.
LIGHT_RADIUS = 120   # pixels

# The "magic" colorkey colour used to punch a transparent hole in the
# darkness surface.  Pure magenta (255, 0, 255) is the traditional choice
# because it never appears in natural game art, making false positives
# (accidental transparent pixels elsewhere) essentially impossible.
# See the render section for a full explanation of how colorkey transparency
# works and why it is the right tool for this job.
COLORKEY = (255, 0, 255)

# Number of gradient rings drawn around the hard light edge to soften the
# transition from lit to dark.  More rings = smoother but slightly more
# CPU work.  8 is imperceptible from 16 at this scale.
GRADIENT_STEPS = 8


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
# Day / Night cycle
# ---------------------------------------------------------------------------

# The GameClock tracks the four-phase cycle (DAY → DUSK → NIGHT → DAWN)
# and computes darkness_alpha (0–230) each frame.
game_clock = GameClock()

# ---------------------------------------------------------------------------
# Darkness / lighting surface
# ---------------------------------------------------------------------------
#
# =============================================================================
# CORE CONCEPT: Two types of Pygame Surface transparency
# =============================================================================
#
# Pygame offers two independent transparency mechanisms.  Understanding when
# to use each is one of the most important Surface-related skills.
#
# --- Type 1: Per-surface alpha  (set_alpha) ---
#   A single integer (0–255) applied uniformly to the ENTIRE surface.
#   Every pixel on the surface is drawn at this opacity when blitted.
#   Set with:  surface.set_alpha(value)
#   Use when:  you want to fade an entire image in/out (e.g., a GUI panel,
#              a screen-wipe transition, our darkness overlay).
#   Limitation: every pixel gets the SAME alpha — you cannot have one region
#               opaque and another transparent using this method alone.
#
# --- Type 2: Per-pixel alpha  (pygame.SRCALPHA) ---
#   Each pixel stores its own (R, G, B, A) value.  Pixels can have different
#   alpha values — fully opaque next to fully transparent on the same surface.
#   Created with:  pygame.Surface((w, h), pygame.SRCALPHA)
#   Use when:  you need irregular transparent shapes (sprite cutouts, soft
#              glows, explosion particles with feathered edges).
#   Limitation: SRCALPHA surfaces are significantly SLOWER to blit because
#               SDL must blend every pixel individually.
#   FATAL CONFLICT: set_alpha() is IGNORED on SRCALPHA surfaces.  The two
#               systems cannot be combined on the same surface.  This was the
#               bug in the previous architecture — SRCALPHA was used and then
#               set_alpha() was called expecting a global fade, which silently
#               did nothing.
#
# --- Type 3: Colorkey transparency  (set_colorkey) ---
#   A single "magic colour" is designated as fully transparent.  Any pixel
#   drawn in exactly that colour becomes invisible when blitted; all other
#   pixels are fully opaque.
#   Set with:  surface.set_colorkey(color)
#   Why it works alongside set_alpha():
#              Colorkey is a lookup at blit time — it does not write anything
#              to a per-pixel alpha channel, so it does not conflict with
#              set_alpha().  set_alpha() controls overall fade opacity;
#              colorkey controls which specific pixels are skipped entirely.
#              These two mechanisms compose cleanly.
#
# =============================================================================
# OUR STRATEGY: plain surface + colorkey + set_alpha
# =============================================================================
#
# We need both of the following simultaneously:
#   a) A shaped "hole" at the player position (light circle is transparent).
#   b) The whole surface fades in/out via game_clock.darkness_alpha.
#
# A plain surface (no SRCALPHA flag) with a colorkey is the only option that
# supports both.  The render recipe each frame:
#
#   1. darkness_surface.fill((0,0,0))
#      → Reset to solid black — covers the whole screen.
#
#   2. pygame.draw.circle(darkness_surface, COLORKEY, player_pos, LIGHT_RADIUS)
#      → Paint the light pool in the magic color.
#
#   3. darkness_surface.set_colorkey(COLORKEY)
#      → At blit time, every magenta pixel is treated as fully transparent.
#         The circle becomes a "hole" through which the game world shows.
#
#   4. Draw gradient rings (see render phase) to soften the hard edge.
#
#   5. darkness_surface.set_alpha(int(game_clock.darkness_alpha))
#      → Scales the opacity of ALL drawn (non-colorkey) pixels from 0 to 230.
#         At alpha=0 the black surface is invisible (daytime).
#         At alpha=230 the black surface is nearly opaque (night).
#
#   6. screen.blit(darkness_surface, (0, 0))
#      → Composites the darkness + hole onto the game world below.
#
# Colorkey lookup runs entirely in compiled C at blit time — it is
# effectively free compared to per-pixel SRCALPHA blending.  This is the
# standard technique for "fog of war" and lantern/torch light in 2D games.

darkness_surface = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))

# ---------------------------------------------------------------------------
# Debug / HUD font
# ---------------------------------------------------------------------------
# pygame.font.SysFont() loads a font from the operating system's font library
# by name.  "consolas" is a monospace font available on Windows and macOS.
# If it is not found, Pygame falls back to its built-in default font.
# The second argument is the point size.
#
# We create the font ONCE here, outside the loop.  Fonts are expensive to
# construct (they load and rasterise glyph data from disk), and creating a
# new one every frame would add measurable overhead.  Storing it as a variable
# and calling font.render() inside the loop is the correct pattern.
hud_font = pygame.font.SysFont("consolas", 22)

# ---------------------------------------------------------------------------
# Bullet list
# ---------------------------------------------------------------------------
# All active Bullet instances live here. The list grows when the player fires
# and shrinks when bullets leave the screen (culled each frame).
# Using a plain list is fine at this scale; a spatial hash or pool would only
# be necessary with hundreds of simultaneous projectiles.
bullets: list[Bullet] = []

# ---------------------------------------------------------------------------
# Zombie spawning
# ---------------------------------------------------------------------------

def spawn_zombies(count: int, sw: int, sh: int,
                  wall: int, margin: int) -> list:
    """
    Create `count` Zombie instances at random positions along the four edges
    of the playable area, inset past the boundary walls so they start inside
    the collision geometry rather than on top of it.

    WHY spawn near the edges?
    -------------------------
    Starting zombies at the edges gives the player a few seconds of breathing
    room at game-start — the threat is visible and approaching, but not
    immediately on top of them. Spawning at the centre (or on the player)
    removes that tension ramp entirely.

    WHY random positions?
    ---------------------
    Fixed spawn points are memorisable after a few runs. Random edge positions
    make each session feel different without any additional AI work.

    Parameters
    ----------
    count       : int   Number of zombies to create.
    sw, sh      : int   Screen width and height in pixels.
    wall        : int   Boundary wall thickness — spawn points are inset by
                        at least this amount so zombies clear the wall Rect.
    margin      : int   Extra clearance beyond the wall so the full zombie
                        hitbox (ZOMBIE_SIZE px) starts inside the play area.
    """
    inset      = wall + margin   # minimum distance from screen edge
    band_depth = 60              # how deep the spawn strip reaches inward

    # Four rectangular strips, one per screen edge.
    # Each entry: (x_min, x_max, y_min, y_max)
    edge_bands = [
        (inset,                  sw - inset,               inset,                  inset + band_depth),   # TOP
        (inset,                  sw - inset,               sh - inset - band_depth, sh - inset),           # BOTTOM
        (inset,                  inset + band_depth,       inset,                  sh - inset),            # LEFT
        (sw - inset - band_depth, sw - inset,              inset,                  sh - inset),            # RIGHT
    ]

    result = []
    for _ in range(count):
        x_min, x_max, y_min, y_max = random.choice(edge_bands)
        result.append(Zombie(random.randint(x_min, x_max),
                             random.randint(y_min, y_max)))
    return result


# Thickness of the boundary wall — must match WALL_THICKNESS in world.py.
_WALL_T = 20

ZOMBIE_COUNT = random.randint(5, 10)

# ---------------------------------------------------------------------------
# Zombie list
# ---------------------------------------------------------------------------
zombies: list[Zombie] = spawn_zombies(
    count  = ZOMBIE_COUNT,
    sw     = SCREEN_WIDTH,
    sh     = SCREEN_HEIGHT,
    wall   = _WALL_T,
    margin = 10,
)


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

        # --- LEFT MOUSE BUTTON: fire a bullet ---
        # MOUSEBUTTONDOWN fires once per click (not every frame while held),
        # which is correct for a semi-automatic weapon.
        # event.button == 1 is the left mouse button.
        # (button 2 = middle, button 3 = right, 4/5 = scroll wheel)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            # Spawn the bullet at the TIP of the gun barrel, not the player
            # centre. This prevents the bullet from appearing to come from
            # the middle of the body, which looks wrong.
            #
            # The barrel tip is PLAYER_BARREL_LENGTH pixels away from the
            # player centre along the current facing angle. We reconstruct
            # that point using the same cos/sin projection that draw() uses
            # when rendering the barrel line — guaranteeing they match.
            #
            # player.angle is in degrees (stored for readability).
            # cos/sin require radians — convert once here.
            angle_rad = math.radians(player.angle)
            spawn_x   = player.pos.x + math.cos(angle_rad) * PLAYER_BARREL_LENGTH
            spawn_y   = player.pos.y + math.sin(angle_rad) * PLAYER_BARREL_LENGTH

            # Construct the bullet with spawn position, facing angle, and
            # screen dimensions for out-of-bounds culling.
            bullets.append(
                Bullet(spawn_x, spawn_y, player.angle,
                       SCREEN_WIDTH, SCREEN_HEIGHT)
            )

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

    # --- Advance the day/night cycle ---
    # game_clock.update() runs the state machine for this frame:
    #   • Increments the DAY or NIGHT timer by dt.
    #   • During DUSK/DAWN, moves darkness_alpha toward its target at a
    #     constant rate (FADE_SPEED alpha-units per second).
    #   • Transitions between phases when their exit conditions are met.
    # After this call, game_clock.darkness_alpha and game_clock.phase are
    # up-to-date for the render phase below.
    game_clock.update(dt)

    # --- Update all zombies ---
    # Each zombie receives dt, the player's current position, and the full
    # obstacle list so it can seek the player and slide against walls.
    for zombie in zombies:
        zombie.update(dt, player.pos, world.all_rects)

    # --- Update all active bullets and test obstacle collisions ---
    #
    # LIFECYCLE MANAGEMENT — the full pattern explained:
    #
    #   PHASE A: Update every bullet (move it, check screen bounds).
    #   PHASE B: Check every bullet against solid geometry.
    #   PHASE C: Rebuild the list, keeping only survivors.
    #
    # Phases A and B both only SET bullet.alive = False — they never remove
    # from the list. This is deliberate. Removing an item from a list while
    # a for-loop is iterating over it causes Python's internal index pointer
    # to skip the item immediately after the removed one (iterator
    # invalidation). See bullet.py's module docstring for the full worked
    # example of that bug and all three safe alternatives.
    #
    # PHASE A — movement + screen-bounds culling
    for bullet in bullets:
        bullet.update(dt)

    # PHASE B — obstacle collision: walls + interior crates/pillars.
    # We only test bullets that are still alive after Phase A — no point
    # collision-testing a bullet that already flew off-screen.
    for bullet in bullets:
        if bullet.alive:
            bullet.check_collisions(world.all_rects)

    # PHASE C — cull the dead.
    # List comprehension iterates the OLD list without mutation, then
    # rebinds `bullets` to a new list containing only alive bullets.
    # Dead Bullet objects now have zero references → Python's reference-
    # counting GC reclaims their memory immediately, automatically.
    # No manual `del`, no memory leak.
    bullets = [b for b in bullets if b.alive]

    # -----------------------------------------------------------------------
    # PHASE 2D — Combat Collision: bullets vs zombies
    # -----------------------------------------------------------------------
    # Goal: if any bullet's rect overlaps any zombie's rect, destroy both.
    #
    # This is a classic "two-list mutual destruction" problem. Getting it
    # right requires understanding iterator invalidation and choosing the
    # correct removal strategy. All three approaches are documented below
    # so you can understand the trade-offs.
    #
    # =======================================================================
    # WHY the naive approach crashes or silently misses hits
    # =======================================================================
    #
    # Attempt A — remove() inside forward for-loops:
    #
    #   for bullet in bullets:
    #       for zombie in zombies:
    #           if bullet.rect.colliderect(zombie.rect):
    #               bullets.remove(bullet)   # mutates the list being iterated
    #               zombies.remove(zombie)
    #
    #   BUG 1 (iterator invalidation — outer list):
    #     bullets = [B0, B1, B2]. B1 hits a zombie. bullets.remove(B1).
    #     List is now [B0, B2]. Python's internal index advances from 1 → 2.
    #     Index 2 is past the end of the now-2-element list. B2 is never
    #     checked. Any zombie B2 would have hit survives permanently.
    #
    #   BUG 2 (iterator invalidation — inner list):
    #     Same skip problem on the zombies list when a zombie is removed
    #     mid-iteration. The zombie immediately after the removed one is
    #     silently skipped.
    #
    #   BUG 3 (ValueError crash):
    #     If two bullets hit the same zombie in the same frame, the second
    #     bullets.remove(zombie) raises ValueError because the zombie is
    #     already gone. This crashes the game.
    #
    # =======================================================================
    # APPROACH 1 — Backward index iteration with pop()   [used here]
    # =======================================================================
    #
    # Iterating backward with range(len-1, -1, -1) and removing with pop(i)
    # is safe for a SINGLE list because:
    #
    #   pop(i) removes index i and shifts ALL items AFTER i leftward by 1.
    #   If we iterate backward (high index → low index), we only ever visit
    #   indices BELOW the one we just removed. Those indices were NOT shifted.
    #   Therefore no item is ever skipped.
    #
    # Example with bullets = [B0, B1, B2, B3], removing B1 and B3:
    #
    #   i=3: check B3 → hit → pop(3) → list is [B0, B1, B2]. i moves to 2.
    #   i=2: check B2 → no hit. i moves to 1.
    #   i=1: check B1 → hit → pop(1) → list is [B0, B2]. i moves to 0.
    #   i=0: check B0 → no hit. Loop ends.
    #   Result: [B0, B2] ✓  No items skipped.
    #
    # For the TWO-list case we nest two backward loops. When a hit is found
    # we pop from BOTH lists and then `break` out of the inner loop.
    #
    # WHY break after a hit?
    #   After bullets.pop(bi), the bullet at index bi no longer exists.
    #   Continuing the inner zombie loop would try to test a non-existent
    #   bullet. The break exits the inner loop immediately, and the outer
    #   loop's `i` decrements to the next valid bullet index.
    #   (This also implies one bullet kills at most one zombie per frame —
    #   the correct behaviour for a non-piercing projectile.)
    #
    # =======================================================================
    # APPROACH 2 — alive flag + list comprehension   [used for walls above]
    # =======================================================================
    #
    # Mark both objects dead during iteration, rebuild both lists afterward:
    #
    #   for bullet in bullets:
    #       for zombie in zombies:
    #           if bullet.rect.colliderect(zombie.rect):
    #               bullet.alive = False
    #               zombie.alive = False
    #               break
    #   bullets = [b for b in bullets if b.alive]
    #   zombies = [z for z in zombies if z.alive]
    #
    # Advantages: no index arithmetic, survives if you remove the break
    # (naturally handles piercing bullets), and solves BUG 3 because
    # setting a bool False twice is harmless.
    #
    # Disadvantage: allocates two new list objects every frame even when
    # nothing is hit. For this game that cost is negligible.
    #
    # We use the backward-pop approach here (as the prompt requests) to
    # demonstrate the technique. Both approaches are equally correct.
    # =======================================================================

    for bi in range(len(bullets) - 1, -1, -1):
        bullet = bullets[bi]

        for zi in range(len(zombies) - 1, -1, -1):
            zombie = zombies[zi]

            if bullet.rect.colliderect(zombie.rect):
                # Hit confirmed — remove BOTH from their lists immediately.
                #
                # Order matters: remove zombie first (inner list), then bullet
                # (outer list). Removing the bullet first would invalidate bi
                # before the inner loop's pop(zi) runs — though in practice
                # the break below means we never loop again after this point,
                # so either order is safe here. Zombie-first is the convention.
                zombies.pop(zi)
                bullets.pop(bi)

                # Break out of the zombie loop.
                # bi is now invalid (that bullet is gone). Continuing would
                # attempt to test bullets[bi] against more zombies, but
                # bullets[bi] is a DIFFERENT bullet after the pop shifted
                # the list — we'd be testing the wrong bullet entirely.
                break

    # -----------------------------------------------------------------------
    # PHASE 3 – Render
    # -----------------------------------------------------------------------
    # Rendering always starts by clearing last frame's image.
    # screen.fill() paints every pixel with BG_COLOR, erasing stale drawings.
    # Skipping this step causes a "motion blur" ghost trail effect because old
    # frames accumulate on the surface.
    screen.fill(BG_COLOR)

    # Draw order:
    # 1. World geometry — static background layer
    # 2. Bullets — behind the player so the barrel visually "fires" them
    # 3. Player — always on top
    world.draw(screen)
    for bullet in bullets:
        bullet.draw(screen)
    for zombie in zombies:
        zombie.draw(screen)
    player.draw(screen)

    # -----------------------------------------------------------------------
    # Darkness overlay with player light source
    # -----------------------------------------------------------------------
    # This block only does visible work when darkness_alpha > 0.
    # During full daytime (alpha == 0) the blit is effectively a no-op,
    # so we skip all the surface prep to avoid wasted work.
    if game_clock.darkness_alpha > 0:

        # --- Step 1: Reset surface to solid black ---
        # We MUST refill every frame because the player moves — last frame's
        # hole is in the wrong position and must be overwritten.
        # fill() is a single C memset-style call: essentially free.
        darkness_surface.fill((0, 0, 0))

        # Grab the player's integer screen position for all drawing below.
        # player.rect.center is kept up-to-date by _sync_rect() every frame.
        light_pos = player.rect.center   # (int x, int y) tuple

        # --- Step 2: Punch the hard light circle ---
        # Draw a solid circle in COLORKEY (magenta) at the player's position.
        # After set_colorkey() is called, every pixel in this exact colour
        # becomes fully transparent when blitted to the screen.
        #
        # Why magenta (255, 0, 255)?
        # It is the universal "this colour means transparent" convention in
        # sprite work and game tooling.  It never appears in natural game art
        # (no stone wall or zombie is pure magenta), so there is zero risk of
        # accidentally making a non-light pixel transparent.
        pygame.draw.circle(darkness_surface, COLORKEY, light_pos, LIGHT_RADIUS)

        # --- Step 3: Soft gradient falloff rings ---
        #
        # A hard circle edge looks artificial — a real torch or lantern casts
        # light that fades gradually into darkness.  We fake this by drawing
        # several concentric rings just OUTSIDE the main circle, each one
        # slightly larger and progressively more opaque (less transparent).
        #
        # Each ring is drawn as a filled circle in a grey shade, on top of
        # the black background.  The grey shades range from near-black (very
        # close to 0, almost invisible) to medium grey (0, 0, 0, near max).
        # When the darkness surface is blitted, these grey rings appear as a
        # smooth dimming zone between the bright interior and full darkness.
        #
        # Why grey instead of more COLORKEY?
        # COLORKEY is binary — a pixel is either fully transparent (magenta)
        # or fully opaque (any other colour).  To simulate partial brightness
        # we use grey: grey over the black background at reduced overall alpha
        # creates the visual impression of a dim penumbra.
        #
        # The loop runs GRADIENT_STEPS times.
        # Each iteration i goes from 1..GRADIENT_STEPS:
        #   • radius grows from LIGHT_RADIUS outward by (step_size * i)
        #   • grey_value goes from near-black toward mid-grey as i increases
        #     (outermost ring is darkest, matching the surrounding blackness)
        #
        # We draw from OUTERMOST to INNERMOST so each ring paints over the
        # previous one — the innermost grey ring blends into the colorkey
        # circle edge, producing the smooth transition.
        step_size = LIGHT_RADIUS // GRADIENT_STEPS   # pixel width of each band

        for i in range(GRADIENT_STEPS, 0, -1):
            # Radius of this gradient ring — grows with step number.
            ring_radius = LIGHT_RADIUS + (step_size * i)

            # Grey value: i=GRADIENT_STEPS (outermost) → very dark grey (≈15)
            #             i=1 (innermost)  → medium grey (≈90)
            # Linear mapping: grey = 15 + (GRADIENT_STEPS - i) * step
            # This ensures the ring touching the light circle is brightest
            # (closest to "lit") and the outermost ring is nearly black.
            grey = int(15 + (GRADIENT_STEPS - i) * (75 / GRADIENT_STEPS))
            pygame.draw.circle(darkness_surface, (grey, grey, grey),
                               light_pos, ring_radius)

        # Re-draw the hard colorkey circle on top of the gradient rings.
        # The gradient loop above may have partially overwritten the edge of
        # the inner circle with grey pixels.  Re-stamping the colorkey circle
        # guarantees the central light pool is always fully transparent.
        pygame.draw.circle(darkness_surface, COLORKEY, light_pos, LIGHT_RADIUS)

        # --- Step 4: Register the colorkey ---
        # set_colorkey() tells pygame: "when blitting this surface, treat every
        # pixel that exactly matches COLORKEY as if it were not there."
        # This is evaluated per-pixel in C at blit time — not a per-pixel
        # alpha channel, which is why it is compatible with set_alpha().
        #
        # pygame.RLEACCEL is a hint to cache a run-length-encoded version of
        # the surface for faster repeated blitting.  The first blit after
        # set_colorkey() pays a small encoding cost; subsequent blits are
        # faster.  For a surface that changes every frame (because we refill
        # and redraw the circle), the RLE cache is rebuilt each frame, so the
        # hint is mild rather than transformative — but it never hurts.
        darkness_surface.set_colorkey(COLORKEY, pygame.RLEACCEL)

        # --- Step 5: Set global surface opacity ---
        # set_alpha() scales the opacity of all DRAWN pixels uniformly.
        #   alpha = 0   → entire surface invisible (daytime, no overlay)
        #   alpha = 230 → surface nearly opaque (full night darkness)
        #
        # The colorkey pixels (the light circle) are not "drawn" as far as
        # the blitter is concerned — they are skipped entirely.  So set_alpha()
        # only affects the black and grey pixels, which is exactly what we want.
        darkness_surface.set_alpha(int(game_clock.darkness_alpha))

        # --- Step 6: Composite onto the screen ---
        # Blit at (0,0) so the darkness surface perfectly overlays the screen.
        # Pixels that match COLORKEY are skipped → game world shows through.
        # Black pixels are drawn at darkness_alpha opacity → world is dimmed.
        # Grey gradient pixels are drawn at darkness_alpha opacity → soft edge.
        screen.blit(darkness_surface, (0, 0))

    # -----------------------------------------------------------------------
    # HUD — debug phase label
    # -----------------------------------------------------------------------
    # font.render(text, antialias, color) rasterises a string into a new
    # Surface.  It does NOT draw to the screen — it returns a Surface that
    # we then blit at the desired position.
    #
    # antialias=True smooths diagonal edges of the glyphs.  For small fonts
    # on a dark background this improves readability noticeably.
    #
    # We show the phase name and the darkness alpha so it's easy to verify
    # the transition is working correctly during development.
    phase_label = hud_font.render(
        f"{game_clock.phase}  α={int(game_clock.darkness_alpha)}",
        True,           # antialias
        (220, 220, 100) # warm yellow — visible in both day and night
    )
    # Blit the label surface at the top-left corner with a small margin.
    screen.blit(phase_label, (10, 10))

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
