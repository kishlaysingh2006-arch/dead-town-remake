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
  - Exposing a pygame.Rect (hitbox) centred on the position vector

=== Core Concept: The Player Rect ===
The Player keeps its authoritative position as a Vector2 (float) for
sub-pixel precision. Each frame, after movement is applied, we derive a
pygame.Rect centred on that position. This Rect serves two purposes:

  1. COLLISION — the next step will test this Rect against the world's
     static geometry using Rect.colliderect() / Rect.collidelist().

  2. DRAWING — the player body is now drawn from the Rect's bounds rather
     than raw pixel coordinates. This guarantees that what you SEE is
     exactly what the collision system TESTS — no hidden offsets.

Float pos → sync → int Rect → used for collision + drawing
                       ↑
             This one-way sync is critical. The Rect is DERIVED from pos,
             never the other way around. Rect stores only ints, so feeding
             movement back from Rect → pos would accumulate rounding error.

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
# PLAYER_SIZE is the side length of the SQUARE hitbox.
# It replaces the old radius constant so the Rect and the visual are consistent.
# 32 px × 32 px is a comfortable hitbox for a top-down character at this scale.
PLAYER_SIZE   = 32    # width and height of the player Rect in pixels

# Half-size precomputed — used to centre the Rect on pos without repeating
# the division every frame.
PLAYER_HALF   = PLAYER_SIZE // 2   # 16 px

# Player colour – a vivid cyan stands out well against the dark background.
PLAYER_COLOR  = (0, 220, 220)

# A slightly darker outline to add depth to the circle.
PLAYER_OUTLINE_COLOR = (0, 140, 140)

# --- Gun barrel visual constants ---

# How far the barrel line extends beyond the player's edge (pixels).
# BARREL_LENGTH now extends from the Rect's centre to the barrel tip.
# PLAYER_HALF brings us to the edge of the hitbox; BARREL_OVERHANG
# is the additional protrusion beyond it.
BARREL_OVERHANG = 14   # pixels the barrel sticks out past the hitbox edge
BARREL_LENGTH   = PLAYER_HALF + BARREL_OVERHANG   # 30 pixels total from centre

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

    rect : pygame.Rect
        An AABB hitbox centred on self.pos, updated every frame in update().
        Use this for ALL collision queries — never use self.pos directly
        against Rect geometry, because pos is float and Rect is int-based.
    """

    def __init__(self, x: float, y: float) -> None:
        """
        Initialise the player at world position (x, y).

        Parameters
        ----------
        x, y : float
            Starting position in pixels (typically the screen centre).
        """

        # --- Position Vector (source of truth for movement) ---
        # Stored as float so sub-pixel displacement accumulates correctly.
        # The Rect is always derived from this, never the reverse.
        self.pos = pygame.math.Vector2(x, y)

        self.speed = PLAYER_SPEED
        self.angle: float = 0.0

        # --- Hitbox Rect ---
        # Initialise the Rect centred on pos.
        # pygame.Rect(left, top, width, height)
        # To centre a rect of size S on point P:
        #   left = P.x - S/2
        #   top  = P.y - S/2
        # We call _sync_rect() to avoid duplicating that formula here and
        # in update(), keeping the centring logic in exactly one place.
        self.rect = pygame.Rect(0, 0, PLAYER_SIZE, PLAYER_SIZE)
        self._sync_rect()   # set rect.topleft correctly right away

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

        # --- Step 5: Sync the hitbox Rect to the new float position ---
        # After pos moves, the Rect must be repositioned to match.
        # This is the one-way bridge: float pos → int Rect.
        # The Rect is now ready for collision queries this frame.
        self._sync_rect()

        # --- Step 6: Update the facing angle toward the mouse ---
        # Kept in its own method to separate locomotion from aiming logic.
        self._update_aim()

    # -----------------------------------------------------------------------
    def _sync_rect(self) -> None:
        """
        Centre self.rect on self.pos.

        Called after every position update so the hitbox always reflects
        the current location.

        Why a separate method?
        ----------------------
        The centring formula (topleft = pos - half_size) is used in both
        __init__ and update().  Isolating it here obeys the DRY principle
        (Don't Repeat Yourself) — one place to fix if PLAYER_SIZE changes.

        The conversion from float → int is handled implicitly by Rect:
        assigning a float to rect.x or rect.centerx truncates to int.
        We use round() explicitly to minimise the half-pixel bias that
        plain truncation introduces.
        """
        # Set the rect's top-left corner so its centre lands on pos.
        # round() gives us the nearest integer, which is more accurate than
        # int() (which always floors, biasing movement upward and leftward).
        self.rect.topleft = (
            round(self.pos.x) - PLAYER_HALF,
            round(self.pos.y) - PLAYER_HALF,
        )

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
        Renders the player body (rectangle) and the directional gun barrel
        (line) onto `surface` using Pygame's primitive drawing functions.

        Visual is now driven entirely by self.rect, which is derived from
        self.pos each frame. This ensures the drawn shape is pixel-perfect
        with the collision hitbox — you see exactly what you collide with.

        Draw order within this method:
          1. Filled rectangle  — the player body (same bounds as hitbox)
          2. Barrel line       — drawn on top so it's always visible
          3. Outline border    — drawn last, sits over body and barrel

        Parameters
        ----------
        surface : pygame.Surface
            The display surface returned by pygame.display.set_mode().
        """

        # --- Draw 1: Filled body rectangle ---
        # pygame.draw.rect() accepts a Rect directly — no manual (x,y,w,h)
        # tuple needed. width=0 (default omitted) = filled rectangle.
        pygame.draw.rect(surface, PLAYER_COLOR, self.rect)

        # --- Draw 2: Gun barrel line ---
        # The barrel starts at the Rect's centre and projects outward.
        # self.rect.center is a (int, int) tuple maintained automatically
        # by Pygame whenever rect.topleft changes.
        cx, cy = self.rect.center    # integer centre of the hitbox

        angle_rad    = math.radians(self.angle)
        barrel_end_x = cx + math.cos(angle_rad) * BARREL_LENGTH
        barrel_end_y = cy + math.sin(angle_rad) * BARREL_LENGTH
        barrel_end   = (round(barrel_end_x), round(barrel_end_y))

        pygame.draw.line(surface, BARREL_COLOR, (cx, cy), barrel_end, BARREL_WIDTH)

        # --- Draw 3: Outline border (drawn last = always on top) ---
        # width=2 draws only the border, leaving the fill intact.
        pygame.draw.rect(surface, PLAYER_OUTLINE_COLOR, self.rect, 2)
