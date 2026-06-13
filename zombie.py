"""
zombie.py - The Zombie Enemy Entity
=====================================
This module defines the Zombie class, which represents a single enemy that
chases the player using a simple "Seek" AI behaviour.

=============================================================================
CORE CONCEPT: "Seek" Steering Behaviour
=============================================================================

"Seek" is the simplest meaningful AI behaviour in game development, first
formalized by Craig Reynolds in his 1999 paper "Steering Behaviors For
Autonomous Characters". The idea is elegant:

    desired_velocity = normalize(target_position - agent_position) * max_speed

In plain English: every frame, the agent looks at where the target IS RIGHT
NOW, figures out the direction from itself to that target, and moves in that
direction at full speed.

This is fundamentally different from pre-computed pathfinding (e.g., A*),
which plans a route once and follows it. Seek is REACTIVE — it recalculates
direction every single frame. That means:

  • If the target moves, the zombie immediately adjusts course.
  • No graph, no waypoints, no path memory needed.
  • The "intelligence" emerges from a single line of math per frame.

The trade-off: Seek has no concept of obstacles. A pure Seek agent walks
straight through walls. That's why we pair it with the SAME axis-separated
AABB collision system the player uses — the physics layer handles obstacle
avoidance implicitly, without any pathfinding logic.

=============================================================================
HOW SEEK CONNECTS TO THE TRIGONOMETRY
=============================================================================

Here is the full pipeline that runs every frame for each zombie:

STEP 1 — Compute the "look" vector  (same as player mouse-look)
-----------------------------------------------------------------
We need the vector pointing FROM the zombie TO the player:

    dx = player_pos.x - zombie_pos.x   (positive → player is to the right)
    dy = player_pos.y - zombie_pos.y   (positive → player is below)

This vector has length = distance between zombie and player.
Its direction = the angle we want to travel in.

STEP 2 — Convert the vector to an angle with math.atan2
---------------------------------------------------------
We already learned atan2 in player.py for mouse-look. The same logic applies:

    angle_rad = math.atan2(dy, dx)

Why atan2 and not atan(dy/dx)?
  1. atan crashes when dx == 0 (zombie directly above/below the player).
  2. atan only covers half the circle (−90° to +90°). atan2 covers the full
     circle (−π to +π) by using the SIGNS of both dy and dx to resolve
     the quadrant ambiguity.

At this point we have a single float: the angle (in radians) pointing
from the zombie toward the player. This angle is freshly recalculated
every frame, so it automatically tracks a moving player.

STEP 3 — Convert the angle BACK to a unit direction vector with cos/sin
-------------------------------------------------------------------------
This is the INVERSE of what atan2 just did:

    atan2 :  (dx, dy) → θ           (vector to angle)
    cos/sin: θ        → (dx, dy)    (angle back to unit vector)

The unit circle identity gives us:
    vx = math.cos(angle_rad)    ← x-component of a vector of length 1
    vy = math.sin(angle_rad)    ← y-component of a vector of length 1

Proof that this is a unit vector: sqrt(cos²θ + sin²θ) = sqrt(1) = 1  ✓

STEP 4 — Scale by speed and dt for frame-rate-independent movement
-------------------------------------------------------------------
    pos.x += vx * speed * dt
    pos.y += vy * speed * dt

Multiplying by `speed` (pixels/second) gives the zombie its velocity
magnitude. Multiplying by `dt` (seconds/frame) converts that to
pixels/frame — frame-rate-independent, exactly like the player and bullets.

WHY do we go vector → angle → vector?
--------------------------------------
You might wonder: if we already have (dx, dy), why not just normalize that
vector directly and skip the angle entirely?

    # Direct approach (equally valid):
    length = math.sqrt(dx*dx + dy*dy)
    if length > 0:
        vx = (dx / length) * speed * dt
        vy = (dy / length) * speed * dt

Both approaches produce the same result. The atan2 → cos/sin route is taught
here because:
  a) It reinforces that atan2 and cos/sin are exact inverses of each other.
  b) The angle is a useful intermediate value — you'd need it to rotate a
     sprite to face the player, for example.
  c) It matches the pattern in player.py and bullet.py, keeping the codebase
     consistent.

In practice, most production code uses the direct normalization approach
(or Vector2.normalize()) to avoid two trig calls. Both are shown here so
you understand the equivalence.

=============================================================================
AXIS-SEPARATED AABB COLLISION (same as Player — see player.py for full docs)
=============================================================================

The collision resolution here is byte-for-byte identical in logic to the
Player's. It is re-implemented in the Zombie class (rather than shared via
inheritance) because:
  1. Zombies might eventually differ in hitbox size or resolution rules.
  2. Avoiding deep inheritance trees keeps the code easier to reason about.
  3. Each class remains self-contained — easier to read, test, and modify.

Quick reminder of why we separate the axes:
  • Applying dx and dy together, then resolving, can't determine which axis
    caused the penetration → the entity gets "stuck" on corners.
  • Applying dx, resolving, THEN applying dy, resolving produces a smooth
    slide along any wall surface.
"""

import math
import pygame

# ---------------------------------------------------------------------------
# Zombie constants
# ---------------------------------------------------------------------------

# Deliberately slower than the player (PLAYER_SPEED = 250) so the player
# can outrun a single zombie. A swarm becomes threatening via numbers,
# not individual speed.
ZOMBIE_SPEED = 90    # pixels per second

# Hitbox dimensions — same square shape as the player for consistent feel.
# Slightly smaller than the player (28 px vs 32 px) so zombies can fit into
# corridors the player can also navigate.
ZOMBIE_SIZE  = 28    # width and height of the hitbox square in pixels
ZOMBIE_HALF  = ZOMBIE_SIZE // 2   # 14 px — precomputed for centering

# Colour scheme: a sickly dark green body with a darker outline.
# Distinct from the player (cyan) and background (dark grey).
ZOMBIE_COLOR         = (50, 160, 50)    # muted green body
ZOMBIE_OUTLINE_COLOR = (20, 100, 20)    # darker green border
ZOMBIE_EYE_COLOR     = (220, 30, 30)    # red "eyes" — tiny direction indicator


class Zombie:
    """
    An enemy entity that chases the player using Seek AI.

    Attributes
    ----------
    pos : pygame.math.Vector2
        Float-precision world position of the zombie's centre.
        Same pattern as Player — float is the authoritative position,
        the Rect is derived from it.

    speed : float
        Movement speed in pixels per second.

    rect : pygame.Rect
        Integer AABB hitbox centred on pos. Updated every frame.
        Used for collision detection against walls/obstacles AND against
        bullets (checked in main.py).

    angle : float
        Current facing angle in radians toward the player.
        Stored so draw() can render a direction indicator without
        recomputing atan2 a second time.
    """

    def __init__(self, x: float, y: float) -> None:
        """
        Spawn a zombie at world position (x, y).

        Parameters
        ----------
        x, y : float
            Starting position in pixels.
        """
        self.pos   = pygame.math.Vector2(x, y)
        self.speed = ZOMBIE_SPEED
        self.angle = 0.0   # radians; updated each frame to face the player

        # Initialise the hitbox and centre it on pos immediately.
        self.rect = pygame.Rect(0, 0, ZOMBIE_SIZE, ZOMBIE_SIZE)
        self._sync_rect()

    # -----------------------------------------------------------------------
    def update(self, dt: float, player_pos: pygame.math.Vector2,
               obstacles: list) -> None:
        """
        Advance the zombie's AI and physics for one frame.

        This method does three things in order:
          1. SEEK — compute a velocity vector pointing toward the player.
          2. MOVE — apply that velocity with delta time.
          3. COLLIDE — axis-separated AABB resolution against map geometry.

        Parameters
        ----------
        dt : float
            Seconds elapsed since the last frame (delta time).
        player_pos : pygame.math.Vector2
            The player's current world position (centre). Passed in each
            frame — the zombie does NOT import Player, keeping coupling minimal.
        obstacles : list[pygame.Rect]
            All solid Rects from world.all_rects (walls + interior obstacles).
        """

        # ===================================================================
        # PHASE 1 — SEEK AI: compute the direction toward the player
        # ===================================================================
        #
        # The "look" vector points FROM the zombie's current position TO
        # the player's current position. We recompute this EVERY frame, which
        # is the essence of Seek — it perpetually recalculates, so the zombie
        # automatically re-aims if the player moves, dodges, or hides behind
        # a crate.
        #
        # Compare this to a "pre-planned path" (A* pathfinding): A* computes
        # a route once and the agent follows it blindly. Seek never plans ahead;
        # it is purely reactive. This makes it predictable (players learn to
        # dodge it) while remaining convincingly "alive" at low cost.
        #
        #   +--------> +x (right)
        #   |
        #   v           * zombie (zx, zy)
        #   +y            \
        #   (down)         \ ← look vector (dx, dy)
        #                   \
        #                    * player (px, py)
        #
        # dx > 0 → player is to the RIGHT of the zombie
        # dx < 0 → player is to the LEFT
        # dy > 0 → player is BELOW (screen y grows downward)
        # dy < 0 → player is ABOVE

        dx = player_pos.x - self.pos.x
        dy = player_pos.y - self.pos.y

        # --- Convert look vector to an angle with math.atan2 ---
        #
        # atan2(y, x) returns the angle θ in radians from the +x axis to
        # the point (dx, dy), in the range (−π, +π].
        #
        # This handles ALL quadrants correctly (unlike atan(dy/dx) which only
        # covers half the circle) and never divides by zero when dx == 0.
        #
        # The angle is stored on self.angle so draw() can render the direction
        # indicator without doing this calculation twice.
        self.angle = math.atan2(dy, dx)

        # --- Convert the angle BACK to a unit direction vector ---
        #
        # cos(θ) and sin(θ) decompose the angle back into (x, y) components.
        # The resulting vector always has length 1 (by the Pythagorean identity
        # cos²θ + sin²θ = 1), which means speed is uniform in all directions —
        # no diagonal speed bonus, same guarantee as normalizing the player's
        # input vector.
        #
        # This step and the atan2 step above seem circular (vector→angle→vector),
        # but the angle is the important intermediate value: it represents the
        # zombie's "facing direction" as a single human-readable float, usable
        # for sprite rotation or debug displays.
        vx = math.cos(self.angle)   # x-component of the unit direction vector
        vy = math.sin(self.angle)   # y-component of the unit direction vector

        # Scale the unit vector to pixels-per-frame.
        # `vx * ZOMBIE_SPEED` gives pixels-per-second on the x-axis.
        # Multiplying by dt converts to pixels-per-THIS-frame.
        # The zombie will travel exactly ZOMBIE_SPEED px/s regardless of FPS.
        dx_move = vx * self.speed * dt
        dy_move = vy * self.speed * dt

        # ===================================================================
        # PHASE 2 & 3 — MOVE + COLLIDE (axis-separated AABB)
        # ===================================================================
        #
        # We apply dx_move and dy_move in two separate passes, resolving
        # collisions after EACH axis. This is the "wall sliding" technique
        # explained in detail in player.py. The short version:
        #
        #   Applying both axes at once → collision system can't tell which
        #   axis caused penetration → zombie gets stuck on corners.
        #
        #   Applying one axis at a time → each axis is independently resolved
        #   → zombie slides smoothly along any wall surface.
        #
        # This is intentionally the same code pattern as Player.update() —
        # any entity that needs to navigate the world should use this pattern.

        # --- X-axis pass ---
        self.pos.x += dx_move
        self._sync_rect()

        hit_idx = self.rect.collidelist(obstacles)
        if hit_idx != -1:
            hit_rect = obstacles[hit_idx]
            # dx_move > 0 → zombie moved right → right edge is inside obstacle
            #               push right edge to obstacle's left edge
            # dx_move < 0 → zombie moved left  → left edge is inside obstacle
            #               push left edge to obstacle's right edge
            if dx_move > 0:
                self.rect.right = hit_rect.left
            else:
                self.rect.left = hit_rect.right
            # Re-read pos from the snapped Rect so float and int stay in sync.
            self.pos.x = self.rect.left + ZOMBIE_HALF

        # --- Y-axis pass ---
        self.pos.y += dy_move
        self._sync_rect()

        hit_idx = self.rect.collidelist(obstacles)
        if hit_idx != -1:
            hit_rect = obstacles[hit_idx]
            # dy_move > 0 → zombie moved down → bottom edge is inside obstacle
            #               push bottom edge to obstacle's top edge
            # dy_move < 0 → zombie moved up   → top edge is inside obstacle
            #               push top edge to obstacle's bottom edge
            if dy_move > 0:
                self.rect.bottom = hit_rect.top
            else:
                self.rect.top = hit_rect.bottom
            self.pos.y = self.rect.top + ZOMBIE_HALF

        # Final sync: ensure the Rect perfectly reflects the resolved position
        # before draw() uses it. Handles the no-collision case where pos moved
        # freely and the Rect still needs to catch up.
        self._sync_rect()

    # -----------------------------------------------------------------------
    def _sync_rect(self) -> None:
        """
        Centre self.rect on self.pos.

        Identical in purpose to Player._sync_rect(). See player.py for the
        full explanation of why we use round() over int().
        """
        self.rect.topleft = (
            round(self.pos.x) - ZOMBIE_HALF,
            round(self.pos.y) - ZOMBIE_HALF,
        )

    # -----------------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        """
        Render the zombie as a filled square with a border and two small
        "eye" dots that indicate the current facing direction.

        The eyes are cosmetic only — they make it immediately obvious which
        way the zombie is facing without adding any gameplay complexity.

        Draw order:
          1. Filled body rectangle (hitbox-accurate)
          2. Darker outline border
          3. Two red eye dots projected along self.angle

        Parameters
        ----------
        surface : pygame.Surface
            The display surface to draw onto.
        """

        # --- 1. Body ---
        pygame.draw.rect(surface, ZOMBIE_COLOR, self.rect)

        # --- 2. Outline ---
        pygame.draw.rect(surface, ZOMBIE_OUTLINE_COLOR, self.rect, 2)

        # --- 3. Eyes ---
        # Project two points slightly in front of the zombie's centre along
        # its facing angle, offset perpendicular to form left/right eyes.
        #
        # "Forward" unit vector at current angle:
        fwd_x = math.cos(self.angle)
        fwd_y = math.sin(self.angle)

        # "Right" perpendicular — rotate forward 90° clockwise:
        #   right_x = fwd_y,  right_y = -fwd_x
        right_x =  fwd_y
        right_y = -fwd_x

        cx, cy = self.rect.center   # integer centre

        # How far forward and sideways to offset each eye (in pixels).
        EYE_FORWARD  = ZOMBIE_HALF * 0.4   # ~5-6 px toward the front
        EYE_SIDEWAYS = ZOMBIE_HALF * 0.35  # ~5 px left / right of centre
        EYE_RADIUS   = 3

        for side in (+1, -1):   # +1 = right eye, -1 = left eye
            ex = round(cx + fwd_x * EYE_FORWARD + right_x * EYE_SIDEWAYS * side)
            ey = round(cy + fwd_y * EYE_FORWARD + right_y * EYE_SIDEWAYS * side)
            pygame.draw.circle(surface, ZOMBIE_EYE_COLOR, (ex, ey), EYE_RADIUS)
