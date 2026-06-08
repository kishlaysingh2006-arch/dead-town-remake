"""
player.py - The Player Entity
==============================
This module defines the Player class, which is responsible for:
  - Storing the player's position as a 2D Vector
  - Reading WASD keyboard input each frame
  - Building a movement direction vector from that input
  - Normalizing the direction vector (crucial for fair diagonal speed)
  - Applying delta time (dt) so movement is frame-rate independent
  - Calculating the facing angle toward the mouse cursor (mouse-look)
  - Drawing the player and a directional gun-barrel indicator

=== Core Concept: pygame.math.Vector2 ===
A Vector2 is simply a pair of floating-point numbers (x, y) packaged with
useful math operations: addition, subtraction, scalar multiplication, length
calculation, and normalization — all built in.

Using Vector2 instead of raw floats keeps positional math readable and
prevents common bugs (e.g., forgetting to update both x and y when you mean
to move diagonally).

=== Core Concept: Vector Normalization ===
Imagine the player presses W (up) and D (right) at the same time.
The raw input direction vector becomes (1, -1).

Its length (magnitude) is calculated with the Pythagorean theorem:
  |v| = sqrt(x² + y²) = sqrt(1² + (-1)²) = sqrt(2) ≈ 1.414

If we apply speed directly to this un-normalized vector:
  displacement = speed * (1, -1) * dt
the player moves sqrt(2) ≈ 41 % faster diagonally than cardinally.
That's a classic bug and feels very wrong to play.

Normalization fixes this by dividing every component by the vector's
length, producing a new vector with length exactly 1.0 (a "unit vector"):
  normalized = (x / |v|, y / |v|) = (1/√2, -1/√2) ≈ (0.707, -0.707)
  |(0.707, -0.707)| = sqrt(0.707² + 0.707²) = sqrt(0.5 + 0.5) = 1.0  ✓

Now diagonal speed == cardinal speed. The unit vector only encodes
*direction*, not magnitude. We supply the magnitude via `speed * dt`.

=== Core Concept: Mouse-Look with math.atan2 ===

Goal: given the player's position P and the mouse position M, find the
angle θ that the barrel must point so it aims from P toward M.

Step 1 — Build the "look" vector (displacement from player to mouse):
  dx = M.x - P.x     (positive → mouse is to the RIGHT)
  dy = M.y - P.y     (positive → mouse is BELOW, because y grows downward)

Step 2 — Why not just use tan⁻¹(dy/dx)?
  Standard arctan (math.atan) has two fatal problems:
    a) Division-by-zero when dx == 0 (mouse directly above/below player).
    b) It only returns angles in [-90°, +90°], losing the left half-plane.
       atan(1/1) and atan(-1/-1) both return 45°, but one points up-right
       and the other down-left — completely opposite directions.

Step 3 — math.atan2(dy, dx) fixes both problems:
  • It takes TWO separate arguments (dy and dx) so it never divides by zero
    internally; the C runtime handles the dx==0 case as a special branch.
  • It uses the *signs* of both arguments to determine which quadrant the
    angle falls in, returning a value in the full range (-π, +π] radians:

        dx > 0, dy = 0  →  0        rad  (pointing right)
        dx > 0, dy > 0  →  0..π/2   rad  (pointing down-right)
        dx = 0, dy > 0  →  π/2      rad  (pointing straight down)
        dx < 0, dy > 0  →  π/2..π   rad  (pointing down-left)
        dx < 0, dy = 0  →  ±π       rad  (pointing left)
        dx < 0, dy < 0  →  -π..-π/2 rad  (pointing up-left)
        dx = 0, dy < 0  →  -π/2     rad  (pointing straight up)
        dx > 0, dy < 0  →  -π/2..0  rad  (pointing up-right)

  All 360° of the plane are correctly described.

Step 4 — Convert radians to degrees for pygame's rotation functions:
  math.degrees(θ_radians)  →  θ_degrees

Step 5 — The "gun barrel" is drawn as a line starting at the player's
  centre and extending PLAYER_BARREL_LENGTH pixels in the facing direction.
  The end point is derived by projecting along the unit facing vector:
    barrel_end = pos + Vector2(cos θ, sin θ) * BARREL_LENGTH
  cos and sin reconstruct the (x, y) components from the angle — the
  inverse of what atan2 did to find the angle in the first place.
"""

import math    # Provides atan2, cos, sin, degrees — the trig toolbox
import pygame

# ---------------------------------------------------------------------------
# Player-specific constants
# Keep these here (not in main.py) so the player is self-contained.
# ---------------------------------------------------------------------------

# How many pixels per second the player travels at full speed.
# With dt applied, this is hardware-independent.
PLAYER_SPEED  = 250   # pixels per second

# Visual representation dimensions.
PLAYER_RADIUS = 16    # radius of the circle drawn for the player (pixels)

# Player colour – a vivid cyan stands out well against the dark background.
PLAYER_COLOR  = (0, 220, 220)

# A slightly darker outline to add depth to the circle.
PLAYER_OUTLINE_COLOR = (0, 140, 140)

# --- Gun barrel visual constants ---

# How far the barrel line extends beyond the player's edge (pixels).
# The barrel starts at the player's centre and ends at:
#   centre + facing_unit_vector * (PLAYER_RADIUS + BARREL_OVERHANG)
# Adding PLAYER_RADIUS here makes the barrel start visually at the circle's
# rim, not buried inside it.
BARREL_OVERHANG = 14   # pixels the barrel sticks out past the circle edge

# Total barrel length from centre = radius + overhang.
# Computed once as a constant so the draw method stays clean.
BARREL_LENGTH = PLAYER_RADIUS + BARREL_OVERHANG   # 30 pixels total

# Thickness of the barrel line in pixels.
BARREL_WIDTH  = 4

# A bright white barrel contrasts clearly against the cyan body.
BARREL_COLOR  = (230, 230, 230)


class Player:
    """
    Represents the player-controlled character.

    Attributes
    ----------
    pos : pygame.math.Vector2
        The player's current world position (centre of the circle), in pixels.
        Using Vector2 (not plain ints) lets us accumulate sub-pixel movement
        without rounding errors each frame.

    speed : float
        Movement speed in pixels per second.

    angle : float
        The current facing angle in DEGREES, measured from the positive x-axis
        (pointing right) going clockwise (because screen y increases downward).
        Stored as degrees because pygame's trig-free draw operations don't need
        it, but it's handy to expose for future bullet-spawn direction math.
    """

    def __init__(self, x: float, y: float) -> None:
        """
        Initialise the player at world position (x, y).

        Parameters
        ----------
        x, y : float
            Starting position in pixels (typically the screen centre).
        """

        # --- Position Vector ---
        # pygame.math.Vector2 stores (x, y) as floats internally.
        # We use a float vector rather than integer pixel coordinates because
        # movement calculations (speed * dt) produce fractional results.
        # If we rounded to int every frame, slow movement (small dt) would
        # stutter or not move at all due to truncation.
        # The float position is only converted to int at draw-time.
        self.pos = pygame.math.Vector2(x, y)

        # Store speed as an instance attribute so it can later be modified
        # by power-ups, terrain effects, etc. without touching the constant.
        self.speed = PLAYER_SPEED

        # Initial facing angle: 0° means pointing right along the +x axis.
        # atan2 will overwrite this every frame once the mouse moves, but
        # having a sane default prevents a one-frame glitch on startup.
        self.angle: float = 0.0

    # -----------------------------------------------------------------------
    def update(self, dt: float) -> None:
        """
        Called once per frame from the main game loop.
        Reads keyboard state, builds a direction vector, normalizes it,
        then displaces the player's position by (direction * speed * dt).
        Also updates the facing angle toward the current mouse position.

        Parameters
        ----------
        dt : float
            Seconds elapsed since the last frame (delta time).
        """

        # --- Step 1: Sample the keyboard state ---
        # pygame.key.get_pressed() returns a sequence indexed by key constant.
        # It reflects which keys are *held down right now* (not just pressed
        # this frame), which is exactly what we need for smooth movement.
        # Checking events (KEYDOWN) would only move one step per keypress.
        keys = pygame.key.get_pressed()

        # --- Step 2: Build the raw direction vector ---
        # We start with a zero vector and add unit axis contributions based
        # on which keys are held.
        #
        # Pygame's screen coordinate system:
        #   +x → right edge of screen
        #   +y → BOTTOM of screen  (y increases downward, unlike math class)
        #
        # So "move up on screen" means *decreasing* y → we subtract from y.
        # This trips up many beginners, so the comments below are explicit.
        #
        #   Key   Desired screen movement   Effect on vector
        #   ----  -------------------------  ----------------
        #   W     up                         y -= 1
        #   S     down                       y += 1
        #   A     left                       x -= 1
        #   D     right                      x += 1

        direction = pygame.math.Vector2(0, 0)  # start neutral

        if keys[pygame.K_w]:
            direction.y -= 1   # move toward top of screen (y=0)
        if keys[pygame.K_s]:
            direction.y += 1   # move toward bottom of screen (y=SCREEN_HEIGHT)
        if keys[pygame.K_a]:
            direction.x -= 1   # move toward left edge (x=0)
        if keys[pygame.K_d]:
            direction.x += 1   # move toward right edge (x=SCREEN_WIDTH)

        # At this point `direction` can be one of:
        #   (0,  0)  – no keys held            length = 0
        #   (1,  0)  – D only (right)           length = 1
        #   (-1, 0)  – A only (left)            length = 1
        #   (0,  1)  – S only (down)            length = 1
        #   (0, -1)  – W only (up)              length = 1
        #   (1, -1)  – D + W (up-right)         length = √2 ≈ 1.414  ← problem!
        #   (1,  1)  – D + S (down-right)       length = √2 ≈ 1.414  ← problem!
        #   (-1,-1)  – A + W (up-left)          length = √2 ≈ 1.414  ← problem!
        #   (-1, 1)  – A + S (down-left)        length = √2 ≈ 1.414  ← problem!

        # --- Step 3: Normalize (only when the player is actually moving) ---
        # We must guard against normalizing the zero vector (0, 0) because
        # dividing by its length (0) would produce a division-by-zero error.
        # Vector2.length() returns the Euclidean magnitude: sqrt(x² + y²).
        if direction.length() > 0:
            # normalize() returns a NEW Vector2 with the same direction
            # but with length exactly 1.0 (a "unit vector").
            # After this line, ALL 8 possible directions have identical length.
            direction = direction.normalize()

        # --- Step 4: Apply movement with delta time ---
        # Final displacement this frame:
        #
        #   Δpos = direction_unit * speed * dt
        #
        # Breaking this down:
        #   direction_unit  → pure direction, length = 1 (dimensionless)
        #   speed           → pixels per second (our desired magnitude)
        #   dt              → seconds per frame (converts "per second" → "per frame")
        #
        # Result: pixels moved THIS frame, identical across all frame rates.
        #
        # Vector2 supports scalar multiplication natively, so
        # `direction * self.speed * dt` expands to:
        #   Vector2(direction.x * speed * dt, direction.y * speed * dt)
        self.pos += direction * self.speed * dt

        # --- Step 5: Update the facing angle toward the mouse ---
        # This is kept in its own method to separate concerns: locomotion
        # logic lives above, aiming logic lives below.
        self._update_aim()

    # -----------------------------------------------------------------------
    def _update_aim(self) -> None:
        """
        Computes the angle (in degrees) from the player's centre to the
        current mouse cursor position using math.atan2, and stores it in
        self.angle so the draw method can orient the gun barrel.

        This method is private (prefixed with _) because only the Player
        itself should call it — callers use update() as the public API.

        === The Trigonometry, Step by Step ===

        Situation: player circle sits at (px, py).
                   mouse cursor is at   (mx, my).
        We want the angle θ of the vector pointing from P → M.

                           M (mouse)
                           *
                          /|
                         / |
                 hyp    /  | dy = my - py   (positive = mouse is BELOW player)
                       /   |
                      / θ  |
                 P   *-----+
                       dx = mx - px
                       (positive = mouse is RIGHT of player)

        The angle θ satisfies:
            tan(θ) = opposite / adjacent = dy / dx

        Naïve approach — math.atan(dy / dx):
            Problem 1: ZeroDivisionError when dx == 0 (mouse directly above
                       or below the player). Can't divide by zero.
            Problem 2: arctan only returns values in (-90°, +90°).
                       That's only the right half of the unit circle.
                       A mouse in the UPPER-RIGHT and LOWER-RIGHT quadrant
                       would both produce angles in the same range, making
                       it impossible to tell them apart without extra logic.

        Correct approach — math.atan2(dy, dx):
            • Accepts dy and dx as separate arguments — no division happens
              in your code, so dx==0 is handled internally without crashing.
            • Inspects the SIGN of both dy and dx to determine the quadrant,
              returning a value across the full circle (-π, +π] radians.
            • This is the industry-standard function for 2D angle-from-vector
              problems. Every game engine exposes it in some form.

        Converting to degrees:
            math.degrees() simply multiplies radians by (180 / π).
            We store degrees because they're more human-readable during
            debugging (and pygame's future rotate functions also use degrees).
        """

        # Query the OS for the mouse cursor's current screen coordinates.
        # pygame.mouse.get_pos() returns a plain (int, int) tuple; we wrap it
        # in a Vector2 so we can do vector arithmetic on it cleanly.
        mouse_pos = pygame.math.Vector2(pygame.mouse.get_pos())

        # Build the "look" vector: displacement from player centre to mouse.
        #   dx > 0  → mouse is to the right
        #   dx < 0  → mouse is to the left
        #   dy > 0  → mouse is below (remember: screen y grows downward)
        #   dy < 0  → mouse is above
        dx = mouse_pos.x - self.pos.x
        dy = mouse_pos.y - self.pos.y

        # math.atan2(y, dx) — NOTE the argument order: y first, then x.
        # This is a common gotcha; the function signature is atan2(y, x),
        # NOT atan2(x, y). Swapping them would rotate all angles by 90°.
        #
        # Returns angle in radians within (-π, +π].
        angle_radians = math.atan2(dy, dx)

        # Convert to degrees for readability and storage.
        # self.angle is now in the range (-180°, +180°], where:
        #   0°    → facing right
        #   90°   → facing down  (because screen y grows downward)
        #   180°  → facing left
        #   -90°  → facing up
        self.angle = math.degrees(angle_radians)

    # -----------------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        """
        Renders the player body (circle) and the directional gun barrel (line)
        onto `surface` using Pygame's primitive drawing functions.

        Draw order within this method:
          1. Filled circle  — the player body
          2. Barrel line    — drawn on top so it's always visible
          3. Outline ring   — drawn last so it sits over both body and barrel

        Parameters
        ----------
        surface : pygame.Surface
            The display surface returned by pygame.display.set_mode().
        """

        # Convert the float Vector2 position to an integer (x, y) tuple for
        # the drawing API.  We use round() rather than int() to avoid a visual
        # half-pixel bias that makes movement look slightly sluggish upward/left.
        draw_pos = (round(self.pos.x), round(self.pos.y))

        # --- Draw 1: Filled body circle ---
        pygame.draw.circle(surface, PLAYER_COLOR, draw_pos, PLAYER_RADIUS)

        # --- Draw 2: Gun barrel line ---
        # We need the barrel's endpoint in (x, y) pixel coordinates.
        #
        # self.angle is the angle (degrees) that atan2 gave us.
        # To project BARREL_LENGTH pixels along that angle we reverse the
        # atan2 process using cos and sin:
        #
        #   cos(θ) gives the x-component of a unit vector at angle θ
        #   sin(θ) gives the y-component of a unit vector at angle θ
        #
        # Multiplying both by BARREL_LENGTH scales the unit vector to the
        # desired length, then adding self.pos offsets it to world coordinates.
        #
        # math.cos / math.sin expect RADIANS, so we convert back from degrees.
        angle_rad = math.radians(self.angle)

        barrel_end_x = self.pos.x + math.cos(angle_rad) * BARREL_LENGTH
        barrel_end_y = self.pos.y + math.sin(angle_rad) * BARREL_LENGTH

        # Round to int for the drawing API (same reason as draw_pos above).
        barrel_end = (round(barrel_end_x), round(barrel_end_y))

        # Draw the barrel as a thick line from player centre to barrel tip.
        # pygame.draw.line(surface, color, start_pos, end_pos, width)
        pygame.draw.line(surface, BARREL_COLOR, draw_pos, barrel_end, BARREL_WIDTH)

        # --- Draw 3: Outline ring (drawn last = always on top) ---
        # The last argument (width=2) means "border only, 2px thick".
        pygame.draw.circle(surface, PLAYER_OUTLINE_COLOR, draw_pos, PLAYER_RADIUS, 2)
