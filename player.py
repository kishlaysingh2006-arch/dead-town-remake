"""
player.py - The Player Entity
==============================
This module defines the Player class, which is responsible for:
  - Storing the player's position as a 2D Vector
  - Reading WASD keyboard input each frame
  - Building a movement direction vector from that input
  - Normalizing the direction vector (crucial for fair diagonal speed)
  - Applying delta time (dt) so movement is frame-rate independent
  - Drawing the player to the screen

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
"""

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

    # -----------------------------------------------------------------------
    def update(self, dt: float) -> None:
        """
        Called once per frame from the main game loop.
        Reads keyboard state, builds a direction vector, normalizes it,
        then displaces the player's position by (direction * speed * dt).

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

    # -----------------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        """
        Renders the player onto `surface` using Pygame's primitive drawing.
        No sprite images are needed at this stage; a circle is enough to
        prototype and verify movement behaviour.

        Parameters
        ----------
        surface : pygame.Surface
            The display surface returned by pygame.display.set_mode().
        """

        # Convert the float Vector2 position to an integer (x, y) tuple for
        # the drawing API.  We use round() rather than int() to avoid a visual
        # half-pixel bias that makes movement look slightly sluggish upward/left.
        draw_pos = (round(self.pos.x), round(self.pos.y))

        # Draw a filled circle for the player body.
        # pygame.draw.circle(surface, color, center, radius)
        pygame.draw.circle(surface, PLAYER_COLOR, draw_pos, PLAYER_RADIUS)

        # Draw a slightly smaller outline ring on top to add visual depth.
        # The last argument (width=2) means "draw only the border, 2px thick".
        # width=0 (default) would fill the circle, overwriting the body colour.
        pygame.draw.circle(surface, PLAYER_OUTLINE_COLOR, draw_pos, PLAYER_RADIUS, 2)
