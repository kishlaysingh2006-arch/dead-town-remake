"""
world.py - Static Environment / Collision Map
==============================================
This module is responsible for building and drawing the physical world:
  - Solid outer boundary walls that fence the playable area
  - Interior obstacles (crates / pillars) scattered across the warehouse
  - A single draw call that renders every static surface to the screen

No collision RESPONSE is implemented here. This step's job is purely to
define WHERE the solid geometry lives, so the next step can test the player
Rect against these Rects and push the player back out.

=============================================================================
CORE CONCEPT: AABB Collision — What It Is and Why We Use It
=============================================================================

AABB stands for Axis-Aligned Bounding Box.

"Axis-Aligned" means the rectangle's sides are always parallel to the world
axes (horizontal and vertical). The box never rotates.

"Bounding Box" means we approximate a complex shape with a simple rectangle
that fully contains ("bounds") it.

Why use AABBs instead of the exact shape?
-----------------------------------------
Real objects have irregular outlines — a wooden crate isn't a perfect square,
a pillar has rounded edges. Testing whether two arbitrary polygons overlap
requires expensive per-edge math. Testing two AABBs requires only four
comparisons:

    Two rects A and B overlap if and only if ALL four of these are true:
        A.left   < B.right
        A.right  > B.left
        A.top    < B.bottom
        A.bottom > B.top

    Equivalently (the standard short-circuit form):
        NOT (A.right <= B.left  OR  B.right <= A.left  OR
             A.bottom <= B.top  OR  B.bottom <= A.top)

This is O(1) — constant time, no loops. It runs thousands of times per frame
without a measurable performance impact, which is why AABB is the default
collision primitive in almost every 2D game engine.

The trade-off: the bounding box is slightly larger than the real shape, so
two objects can appear to "collide" before their pixels visually touch. For
top-down shooters this is completely acceptable and often goes unnoticed.

=============================================================================
WHY pygame.Rect IS THE STANDARD DATA STRUCTURE
=============================================================================

pygame.Rect stores (x, y, width, height) — exactly the four numbers that
define an AABB — and ships with built-in methods for every common operation:

    rect.colliderect(other)   → True/False overlap test (one pair)
    rect.collidelist(list)    → index of first colliding rect in a list
    rect.collidelistall(list) → list of ALL colliding indices
    rect.clip(other)          → the intersection rectangle
    rect.union(other)         → the smallest rect containing both
    rect.inflate(w, h)        → grow/shrink a copy by (w, h) pixels
    rect.move(dx, dy)         → translate a copy without mutating original
    rect.center / .centerx / .centery / .topleft / …  ← named anchor points

All of the above are implemented in C inside Pygame and are therefore far
faster than equivalent pure-Python code.

Additionally, pygame.draw.rect() accepts a Rect directly, so the same object
used for collision IS the object used for rendering — no conversion needed.

=============================================================================
IMPORTANT: pygame.Rect stores only INTEGERS
=============================================================================
Rect (x, y, w, h) are always int. If you assign a float, Pygame silently
truncates it. This is fine for static geometry (walls never move sub-pixel),
but it is WHY the Player must keep its position as a Vector2 (float) and only
sync to a Rect for collision purposes — never use Rect.x/y as the source of
truth for a moving entity.

=============================================================================
WAREHOUSE LAYOUT  (800 × 600 screen, wall thickness = 20 px)
=============================================================================

  (0,0)─────────────────────────────────────────(800,0)
    │  ╔══════════════════════════════════════╗  │
    │  ║                                      ║  │
    │  ║   [CRATE A]          [CRATE B]       ║  │
    │  ║                                      ║  │
    │  ║              (spawn)                 ║  │
    │  ║                                      ║  │
    │  ║   [PILLAR C]         [PILLAR D]      ║  │
    │  ║                                      ║  │
    │  ╚══════════════════════════════════════╝  │
  (0,600)──────────────────────────────────────(800,600)

  Four boundary walls (top, bottom, left, right) form the outer shell.
  Four interior obstacles create cover and test diagonal collision paths.
"""

import pygame

# ---------------------------------------------------------------------------
# Colour palette for the environment
# ---------------------------------------------------------------------------

# Outer boundary walls — dark grey, distinct from the background but clearly
# structural (not an interactive object).
WALL_COLOR     = (60, 60, 60)

# Interior obstacles rendered as wooden crates / concrete pillars.
# A muted olive-brown reads as "old wood / industrial debris" at a glance.
OBSTACLE_COLOR = (101, 84, 54)

# A slightly darker edge drawn on top of each obstacle for visual depth.
OBSTACLE_EDGE_COLOR = (70, 55, 30)

# Wall thickness in pixels.
# 20 px is wide enough to be visually solid and gives the collision Rect
# a reasonable width to push back against.
WALL_THICKNESS = 20


class World:
    """
    Holds all static geometry for the current map.

    Attributes
    ----------
    wall_rects : list[pygame.Rect]
        The four outer boundary walls.  These are kept separate from obstacle
        Rects so the collision system can treat them differently if needed
        (e.g., walls are inescapable; obstacles could later be destroyed).

    obstacle_rects : list[pygame.Rect]
        Interior solid objects the player must navigate around.

    all_rects : list[pygame.Rect]
        Combined reference list for collision queries that don't care about
        the distinction between walls and obstacles.  It is simply
        wall_rects + obstacle_rects and is built once in __init__.
    """

    def __init__(self, screen_width: int, screen_height: int) -> None:
        """
        Build the warehouse map geometry.

        Every piece of static geometry is a pygame.Rect defined by:
            pygame.Rect(left, top, width, height)

        Where (left, top) is the pixel coordinate of the TOP-LEFT corner,
        and (width, height) are the dimensions in pixels.

        Parameters
        ----------
        screen_width, screen_height : int
            The pixel dimensions of the display surface.  Passing these in
            (rather than hard-coding them) makes the World reusable if the
            resolution ever changes.
        """

        # ---------------------------------------------------------------
        # OUTER BOUNDARY WALLS
        # ---------------------------------------------------------------
        # Strategy: place four Rects that hug each edge of the screen.
        # Each wall spans the full length of its edge so corners are covered.
        #
        # Naming convention: (left, top, width, height)
        #
        #   Top wall    — full width strip along the top edge
        #   Bottom wall — full width strip along the bottom edge
        #   Left wall   — full height strip along the left edge
        #   Right wall  — full height strip along the right edge
        #
        # The left/right walls use the full screen height so they cover the
        # corner pixels that the top/bottom walls already filled.  Overlapping
        # Rects cause no visual or logical problems.

        self.wall_rects: list[pygame.Rect] = [

            # Top wall: starts at (0, 0), spans full width, WALL_THICKNESS tall
            pygame.Rect(0, 0, screen_width, WALL_THICKNESS),

            # Bottom wall: top-left at (0, screen_height - thickness)
            pygame.Rect(0, screen_height - WALL_THICKNESS,
                        screen_width, WALL_THICKNESS),

            # Left wall: starts at (0, 0), WALL_THICKNESS wide, full height
            pygame.Rect(0, 0, WALL_THICKNESS, screen_height),

            # Right wall: top-left at (screen_width - thickness, 0)
            pygame.Rect(screen_width - WALL_THICKNESS, 0,
                        WALL_THICKNESS, screen_height),
        ]

        # ---------------------------------------------------------------
        # INTERIOR OBSTACLES — the warehouse furniture
        # ---------------------------------------------------------------
        # Four objects placed to create interesting movement corridors.
        # The layout is intentionally asymmetric so players can't memorise
        # a trivial path; they must navigate around cover.
        #
        # Each Rect is defined relative to a conceptual grid:
        #   • Upper-left quadrant  → Crate A  (large storage crate)
        #   • Upper-right quadrant → Crate B  (slightly smaller crate)
        #   • Lower-left quadrant  → Pillar C (square concrete pillar)
        #   • Lower-right quadrant → Pillar D (square concrete pillar)
        #
        # All positions are chosen to leave navigable corridors of at least
        # ~80 px — wide enough for the player (32 px hitbox) to pass through.

        self.obstacle_rects: list[pygame.Rect] = [

            # --- Crate A (upper-left) ---
            # A wide crate near the top-left corner, pushed away from the
            # wall to leave a corridor on its right and below it.
            # Rect(left=100, top=100, width=120, height=80)
            pygame.Rect(100, 100, 120, 80),

            # --- Crate B (upper-right) ---
            # Taller, narrower crate near the top-right corner.
            # The asymmetry with Crate A creates an uneven top corridor.
            # Rect(left=560, top=80, width=80, height=110)
            pygame.Rect(560, 80, 80, 110),

            # --- Pillar C (lower-left) ---
            # A square concrete pillar in the lower-left area.
            # Square pillars read clearly as structural supports.
            # Rect(left=130, top=390, width=70, height=70)
            pygame.Rect(130, 390, 70, 70),

            # --- Pillar D (lower-right) ---
            # Slightly offset from Pillar C to break visual symmetry and
            # force the player to adjust their path on the lower half.
            # Rect(left=550, top=360, width=70, height=90)
            pygame.Rect(550, 360, 70, 90),
        ]

        # ---------------------------------------------------------------
        # Combined list for broad-phase collision queries
        # ---------------------------------------------------------------
        # The collision system will call rect.collidelist(world.all_rects)
        # to check the player against every solid surface in one call.
        # Building it once here avoids re-concatenating every frame.
        self.all_rects: list[pygame.Rect] = self.wall_rects + self.obstacle_rects

    # -----------------------------------------------------------------------
    def draw(self, surface: pygame.Surface) -> None:
        """
        Render every piece of static geometry onto `surface`.

        Draw order:
          1. Walls   — drawn first so obstacles appear "in front of" them
          2. Obstacles (filled) — the solid body
          3. Obstacles (edge)   — a darker 2-pixel border for visual depth

        Using pygame.draw.rect() with the same Rect objects that the
        collision system uses means the visual representation is always
        pixel-perfect with the hitbox — no hidden offset bugs.

        Parameters
        ----------
        surface : pygame.Surface
            The display surface to draw onto.
        """

        # --- Draw boundary walls ---
        # width=0 (default) fills the rectangle.
        for wall in self.wall_rects:
            pygame.draw.rect(surface, WALL_COLOR, wall)

        # --- Draw obstacle bodies ---
        for obs in self.obstacle_rects:
            # Fill the obstacle with the main obstacle colour.
            pygame.draw.rect(surface, OBSTACLE_COLOR, obs)

            # Draw a 2-pixel border over the filled body.
            # width=2 draws only the outline, leaving the fill intact.
            # This gives each obstacle a chiselled, three-dimensional look.
            pygame.draw.rect(surface, OBSTACLE_EDGE_COLOR, obs, 2)
