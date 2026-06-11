"""
bullet.py - The Bullet Projectile
===================================
This module defines the Bullet class, which represents a single fired round.
Each bullet is independent: it owns its own position, velocity, and lifetime.

=============================================================================
CORE CONCEPT: Converting an Angle into a Direction Vector with cos / sin
=============================================================================

When the player fires, we already know the facing angle θ (in radians) that
atan2 computed. We need to turn that single number into a 2D velocity vector
(vx, vy) that moves the bullet in the correct direction each frame.

This is the INVERSE of what atan2 did:
  atan2   : (dx, dy)  →  θ          (vector to angle)
  cos/sin : θ         →  (dx, dy)   (angle back to vector)

--- The Unit Circle ---
Picture a circle of radius 1 centred at the origin.
A point on that circle at angle θ (measured from the +x axis, going
clockwise because screen-y increases downward) has coordinates:

        x = cos(θ)
        y = sin(θ)

This gives a vector of length exactly 1.0 — a unit vector — pointing
in the direction θ. Proof:
    length = sqrt(cos²θ + sin²θ) = sqrt(1) = 1   (Pythagorean identity)

The key intuition for each axis:
  • cos(θ)  →  x-component  (how far RIGHT the direction points)
              θ=0°   → cos(0)   =  1.0   pure right
              θ=90°  → cos(π/2) =  0.0   no horizontal component
              θ=180° → cos(π)   = -1.0   pure left

  • sin(θ)  →  y-component  (how far DOWN the direction points)
              θ=0°   → sin(0)   =  0.0   no vertical component
              θ=90°  → sin(π/2) =  1.0   pure down  (screen y grows down!)
              θ=180° → sin(π)   =  0.0   no vertical component
              θ=270° → sin(3π/2)= -1.0   pure up

--- Scaling to bullet speed ---
The unit vector gives direction but has no speed of its own.
We multiply by BULLET_SPEED (pixels per second) to get a velocity vector:

    vx = cos(θ) * BULLET_SPEED   # pixels per second in the x direction
    vy = sin(θ) * BULLET_SPEED   # pixels per second in the y direction

Then each frame:
    pos.x += vx * dt
    pos.y += vy * dt

Because the direction vector had length 1, the bullet travels at exactly
BULLET_SPEED pixels per second in ALL directions — no diagonal speed
advantage, for the same reason we normalize the player's input vector.

--- Why radians, not degrees? ---
math.cos() and math.sin() expect radians. Degrees are human-friendly for
display and storage (player.angle is in degrees for readability), but all
trig functions in the math module operate in radians.  The conversion is:
    radians = degrees * π / 180        (math.radians())
    degrees = radians * 180 / π        (math.degrees())

We store player.angle as degrees and convert to radians exactly once,
at the moment we construct the bullet's velocity vector. After that,
the bullet works purely with (vx, vy) and never needs the angle again.

=============================================================================
LIFETIME AND OUT-OF-BOUNDS CULLING
=============================================================================
Bullets that leave the screen must be removed. Without culling, a List of
bullets would grow forever, eating memory and CPU cycles for invisible
projectiles that will never hit anything.

We flag bullets with `self.alive = False` when they exit the screen bounds.
main.py removes dead bullets from the list after each update pass:
    bullets = [b for b in bullets if b.alive]

This is safer than removing items from a list while iterating over it,
which causes index-skipping bugs in Python.
"""

import math
import pygame

# ---------------------------------------------------------------------------
# Bullet constants
# ---------------------------------------------------------------------------

# Pixels per second the bullet travels.
# High enough to cross the 800 px screen in ~0.4 seconds — fast but visible.
BULLET_SPEED = 600   # px/s

# Visual radius of the bullet circle in pixels.
# Small enough to look like a round, but large enough to be clearly visible.
BULLET_RADIUS = 4    # px

# Bright yellow — pops against dark background and dark obstacles.
BULLET_COLOR = (255, 230, 50)

# A slightly warmer core for a glowing appearance (drawn on top of main dot).
BULLET_CORE_COLOR = (255, 255, 200)


class Bullet:
    """
    A single projectile fired by the player.

    Attributes
    ----------
    pos : pygame.math.Vector2
        Current world position of the bullet centre (float precision).

    vel : pygame.math.Vector2
        Velocity vector in pixels per second.
        Computed once at construction from the firing angle using cos/sin.
        Never changes after init — bullets travel in a straight line.

    alive : bool
        True while the bullet is inside the screen.  Set to False when the
        bullet exits; main.py removes it from the active list that frame.
    """

    def __init__(self, x: float, y: float, angle_degrees: float,
                 screen_width: int, screen_height: int) -> None:
        """
        Create a bullet at position (x, y) travelling in the direction
        defined by angle_degrees.

        Parameters
        ----------
        x, y : float
            Spawn position — should be the tip of the player's gun barrel
            so the bullet visually originates from the weapon, not the body.

        angle_degrees : float
            The player's current facing angle in DEGREES (as stored in
            player.angle). Internally converted to radians for cos/sin.

        screen_width, screen_height : int
            Display dimensions used for out-of-bounds culling.
        """

        # Store spawn position as a float Vector2 for sub-pixel accuracy.
        # Bullets move fast; using integers would cause visible jitter.
        self.pos = pygame.math.Vector2(x, y)

        # --- Convert angle to a velocity vector ---
        # player.angle is in degrees (readable, matches atan2's output).
        # cos() and sin() require radians — convert once, right here.
        angle_rad = math.radians(angle_degrees)

        # cos(θ) gives the x-component of a unit vector at this angle.
        # sin(θ) gives the y-component.
        # Together they form a direction vector of length 1.
        # Multiplying by BULLET_SPEED scales it to pixels-per-second.
        #
        # Detailed breakdown:
        #   angle_degrees =   0° → angle_rad = 0
        #                      → cos(0)=1, sin(0)=0 → vel=(600, 0)    pure right ✓
        #   angle_degrees =  90° → angle_rad = π/2
        #                      → cos(π/2)≈0, sin(π/2)=1 → vel=(0, 600) pure down ✓
        #   angle_degrees = 180° → angle_rad = π
        #                      → cos(π)=-1, sin(π)≈0 → vel=(-600,0)   pure left ✓
        #   angle_degrees = -90° → angle_rad = -π/2
        #                      → cos(-π/2)≈0, sin(-π/2)=-1→vel=(0,-600) pure up ✓
        self.vel = pygame.math.Vector2(
            math.cos(angle_rad) * BULLET_SPEED,   # vx: px/s along x-axis
            math.sin(angle_rad) * BULLET_SPEED,   # vy: px/s along y-axis
        )

        # Cache screen dimensions for the out-of-bounds check in update().
        self._screen_w = screen_width
        self._screen_h = screen_height

        # Bullets start alive; update() will flip this when they exit.
        self.alive: bool = True

    # -----------------------------------------------------------------------
    def update(self, dt: float) -> None:
        """
        Advance the bullet's position by vel * dt and mark it dead if it
        has left the visible screen area.

        Called every frame for every bullet in main.py's bullet list.

        Parameters
        ----------
        dt : float
            Seconds since the last frame (delta time from the game loop).
        """

        # Move the bullet along its pre-computed velocity vector.
        # vel is in pixels/second; multiplying by dt converts to pixels/frame.
        # This is identical to how the player moves — frame-rate independent.
        self.pos += self.vel * dt

        # --- Out-of-bounds culling ---
        # Check whether the bullet centre has left the screen rectangle.
        # We use a small margin (BULLET_RADIUS) so a bullet is only removed
        # once it is fully off-screen, not the moment its centre crosses.
        margin = BULLET_RADIUS
        if (self.pos.x < -margin or self.pos.x > self._screen_w + margin or
                self.pos.y < -margin or self.pos.y > self._screen_h + margin):
            # Signal to main.py that this bullet should be removed.
            self.alive = False

    # -----------------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        """
        Render the bullet as a small glowing circle.

        Two overlapping circles create a simple "hot core" effect without
        needing any image assets:
          1. Outer circle — full radius, yellow body
          2. Inner circle — half radius, near-white core (brighter centre)

        Parameters
        ----------
        surface : pygame.Surface
            The display surface to draw onto.
        """

        # Convert float pos to integer tuple for Pygame's draw functions.
        # round() rather than int() to avoid the half-pixel leftward bias.
        draw_pos = (round(self.pos.x), round(self.pos.y))

        # Outer glow / body — full BULLET_RADIUS, bright yellow.
        pygame.draw.circle(surface, BULLET_COLOR, draw_pos, BULLET_RADIUS)

        # Inner core — smaller radius, near-white, gives a luminous look.
        # Drawn ON TOP of the outer circle so it's always visible.
        core_radius = max(1, BULLET_RADIUS // 2)   # at least 1 px
        pygame.draw.circle(surface, BULLET_CORE_COLOR, draw_pos, core_radius)
