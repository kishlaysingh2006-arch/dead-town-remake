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
CORE CONCEPT: Object Lifecycles and "Garbage Collection" in Game Development
=============================================================================

In a game, objects are born, live for a while, then must die cleanly.
Managing that death is called "lifecycle management" or, informally,
"garbage collection" (though that term technically refers to the language
runtime's automatic memory reclamation — Python does have a real GC).

--- Why bullets need explicit lifecycle management ---
A bullet object takes up memory and CPU time:
  • Its entry in the bullets list holds a reference (keeps it in memory).
  • bullet.update(dt) runs every frame — wasted work for an off-screen bullet.
  • bullet.draw() runs every frame — drawing invisible pixels wastes the GPU.

Without culling, every shot ever fired stays in memory and is processed
forever. After a few minutes of shooting, you'd have thousands of invisible
bullets eating CPU and memory — a classic "memory leak" pattern.

--- The `alive` flag approach ---
We use a boolean flag `self.alive` as a deferred destruction signal:
  1. bullet.update() sets alive=False when the bullet should die.
  2. bullet.check_collisions() also sets alive=False on obstacle hit.
  3. main.py reads the flag AFTER the update loop and rebuilds the list.

This separates "deciding to die" from "actually being removed", which is
the safe pattern. The alternative — removing from the list mid-loop — has
a nasty bug described below.

=============================================================================
THE ITERATOR INVALIDATION BUG: Why you can't delete while iterating
=============================================================================

This is one of the most common bugs beginners encounter. Understand it once
and you'll never hit it again.

--- The bug, illustrated ---

Suppose bullets = [A, B, C, D] and we want to remove B and D.

Attempt: remove inside a for-loop:

    for bullet in bullets:          # Python internally tracks index i=0
        if should_die(bullet):
            bullets.remove(bullet)

  Iteration 1: i=0, bullet=A. No remove. Move to i=1.
  Iteration 2: i=1, bullet=B. Remove B. List is now [A, C, D].
               Python advances to i=2... which is now D (C was at 1!).
               C is SKIPPED entirely. ← The bug.
  Iteration 3: i=2, bullet=D. Remove D. List is now [A, C].
               Python advances to i=3 — past end of list. Loop ends.

Result: C was never processed. In a game this means one bullet per frame
gets skipped — it stops moving, or stops being checked for collisions.
Worse, the symptom appears random because it only happens when two
adjacent bullets die in the same frame.

--- Fix 1: Iterate backwards ---
Removing from the END of the list doesn't shift earlier indices:

    for i in range(len(bullets) - 1, -1, -1):   # count down from last index
        if should_die(bullets[i]):
            bullets.pop(i)   # safe: only shifts items AFTER i, which we won't visit

This works, but the backwards range is a bit cryptic for readers.

--- Fix 2: Build a new list (list comprehension) — our chosen approach ---

    bullets = [b for b in bullets if b.alive]

Python iterates the OLD list fully (no mutation), then replaces the
reference `bullets` with a brand-new list containing only survivors.
The dead Bullet objects now have zero references pointing to them,
so Python's reference-counting GC reclaims their memory automatically.

This is the most Pythonic approach: readable, safe, and creates no
hidden state. The cost is one list allocation per frame, which is
negligible for the bullet counts in this game.

--- Fix 3: Separate "to_remove" list ---
Collect indices or objects during iteration, remove afterwards:

    to_remove = []
    for i, bullet in enumerate(bullets):
        if should_die(bullet):
            to_remove.append(i)
    for i in reversed(to_remove):   # remove back-to-front to preserve indices
        bullets.pop(i)

This is useful when you need to do more than just filter (e.g., spawn a
particle effect for each removed bullet), but is more verbose than the
comprehension approach for simple culling.

--- Python's reference-counting garbage collector ---
Python tracks how many variables point to each object (the "reference count").
When that count hits zero, the memory is freed immediately.

When we do:   bullets = [b for b in bullets if b.alive]
  • Old list object's ref count drops to 0 → freed.
  • Each dead Bullet's ref count drops to 0 → freed.
  • All memory reclaimed in the same expression, no manual del needed.

This is why Python rarely has "memory leaks" from temporary objects — as
long as you stop holding references, the GC does the rest automatically.

=============================================================================
BULLET–OBSTACLE COLLISION
=============================================================================
A bullet is a fast-moving point. We approximate it with a small square Rect
(side = BULLET_RADIUS * 2) for collision testing rather than a circle,
because pygame.Rect.collidelist() is a C-level function and far faster than
any Python circle-vs-rect intersection math we could write.

The approximation error (square vs circle) is ± BULLET_RADIUS pixels — at
most 4 px — which is imperceptible at 600 px/s bullet speed.

If the bullet's Rect overlaps any obstacle Rect, the bullet dies instantly.
No bounce, no penetration — this is correct for solid stone walls and
wooden crates. Ricochet behaviour could be added later by reflecting the
velocity vector across the obstacle's surface normal.

=============================================================================
CORE CONCEPT: Why we sync a pygame.Rect to a Vector2 every frame
=============================================================================

This codebase uses TWO parallel representations for every moving entity:

    self.pos  — a pygame.math.Vector2 (floats)
    self.rect — a pygame.Rect          (integers)

They represent the SAME position, but serve different masters:

  self.pos  is the PHYSICS truth.
    It accumulates sub-pixel movement without rounding loss.
    At 600 px/s and 60 FPS, each frame moves the bullet exactly 10.0 px.
    At 144 FPS the same bullet moves 4.166... px per frame — a fraction
    that cannot be stored in an integer without truncation error.
    If we moved using only a Rect, those fractional pixels vanish each
    frame and the bullet creeps slower than its stated speed.

  self.rect is the COLLISION truth.
    pygame's entire collision API (colliderect, collidelist, etc.) operates
    on Rect objects. These are C structs with integer fields — fast,
    cache-friendly, and callable from compiled C code without the overhead
    of Python attribute lookups.
    You CANNOT pass a Vector2 to collidelist(). The collision system speaks
    only Rect.

The sync step — self.rect.center = (round(pos.x), round(pos.y)) — is the
bridge between the two worlds. It runs once per frame, immediately after
pos is updated, so the Rect is ALWAYS a faithful integer snapshot of the
float position before any collision query happens.

    WRONG order (stale rect bug):
        old_pos → old_rect → colliderect() → move pos → [rect still old!]
        The collision query used last frame's position. A fast bullet can
        tunnel through a thin wall between frames — it was on one side
        when tested, on the other side when drawn. Classic tunneling bug.

    CORRECT order (this implementation):
        move pos → sync rect → colliderect() → draw from rect
        The rect is always fresh when tested and drawn.

Pygame's own Sprite class uses this exact pattern internally. Any engine
that separates "simulation precision" (floats) from "collision queries"
(integer rects) must perform this sync step. In larger engines it is
sometimes called "writing the broad-phase transform."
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
        This is the PHYSICS source of truth — all movement math is done
        here to avoid rounding errors from integer truncation.

    vel : pygame.math.Vector2
        Velocity vector in pixels per second.
        Computed once at construction from the firing angle using cos/sin.
        Never changes after init — bullets travel in a straight line.

    rect : pygame.Rect
        Integer AABB hitbox centred on self.pos.
        This is the COLLISION source of truth — all collision queries use
        this Rect because pygame's collision API operates on integer Rects,
        not float vectors.
        Synced to self.pos every frame in update(), immediately after the
        position changes. See the module docstring section "Why we sync a
        pygame.Rect to a Vector2 every frame" for the full explanation.

    alive : bool
        True while the bullet is active. Set to False by update() when the
        bullet leaves the screen, or by check_collisions() when it hits an
        obstacle. main.py reads this flag and rebuilds the list each frame,
        dropping any bullet whose alive flag is False.
        See the module-level docstring for a full explanation of WHY we use
        a flag + post-loop filter rather than removing mid-iteration.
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

        # --- Persistent hitbox Rect ---
        # Size: BULLET_RADIUS*2 square (8×8 px), centred on the spawn position.
        #
        # WHY persistent instead of building a fresh Rect each collision call?
        # The previous architecture built a temporary Rect inside
        # check_collisions() on every call and discarded it immediately.
        # That worked for wall collisions, but combat collision in main.py
        # needs to call bullet.rect.colliderect(zombie.rect) directly —
        # there is no hook to inject a freshly-built Rect from outside.
        # Making self.rect a persistent attribute means any caller can access
        # an always-current hitbox without needing to know the bullet's radius
        # or how to centre a rect on a vector.
        #
        # The rect is kept current by _sync_rect(), called at the END of
        # every update() call — see update() for the explanation of why sync
        # must happen AFTER movement, not before.
        size = BULLET_RADIUS * 2   # 8 px wide and tall
        self.rect = pygame.Rect(0, 0, size, size)
        self._sync_rect()   # centre on spawn position immediately

    # -----------------------------------------------------------------------
    def _sync_rect(self) -> None:
        """
        Snap self.rect's centre to the current self.pos (float → int).

        This is the critical bridge between the float physics world and the
        integer collision world. It must be called every time self.pos changes
        so that self.rect is never stale when a collision query runs.

        Why round() and not int()?
        --------------------------
        int() truncates toward zero — it always floors positive numbers.
        A bullet at pos.x = 99.7 would produce rect.centerx = 99, placing
        the hitbox a full 0.7 px to the left of where the bullet visually is.
        Over many frames this biases all hitboxes leftward and upward.

        round() maps to the nearest integer, so the error is at most ±0.5 px
        and averages to zero over time. For a hitbox the player can see, this
        is the correct choice.
        """
        self.rect.center = (round(self.pos.x), round(self.pos.y))

    # -----------------------------------------------------------------------
    def update(self, dt: float) -> None:
        """
        Advance the bullet's position by vel * dt, sync the hitbox rect,
        then check whether it has left the visible screen.

        The critical ordering inside this method is:

            1. Move pos      (float arithmetic — sub-pixel precision)
            2. Sync rect     (float → int snapshot for collision queries)
            3. Bounds check  (uses the updated pos, marks dead if off-screen)

        Step 2 MUST come after Step 1 and before any collision test.
        If the rect were synced at the START of update() it would reflect
        last frame's position — a fast bullet could cross a thin obstacle
        between frames and the stale rect would miss the hit entirely
        (the classic "tunneling" bug).

        Obstacle collision is handled separately in check_collisions() so
        that each responsibility lives in its own clearly named method.

        Parameters
        ----------
        dt : float
            Seconds since the last frame (delta time from the game loop).
        """

        # STEP 1 — Move the bullet along its pre-computed velocity vector.
        # vel is in pixels/second; multiplying by dt converts to pixels/frame.
        self.pos += self.vel * dt

        # STEP 2 — Sync the integer rect to the new float position.
        # This must happen here, immediately after the move, so every
        # downstream system (check_collisions, combat in main.py, draw)
        # sees an up-to-date hitbox for this frame.
        self._sync_rect()

        # STEP 3 — Out-of-bounds culling.
        # Use a BULLET_RADIUS margin so a bullet is removed only once it is
        # fully off-screen, not the instant its centre crosses the edge.
        # This prevents a visible "pop" for bullets grazing the screen edge.
        margin = BULLET_RADIUS
        if (self.pos.x < -margin or self.pos.x > self._screen_w + margin or
                self.pos.y < -margin or self.pos.y > self._screen_h + margin):
            self.alive = False

    # -----------------------------------------------------------------------
    def check_collisions(self, obstacles: list) -> None:
        """
        Test self.rect against every obstacle Rect in the list.
        If any overlap is found, mark the bullet dead.

        Now that self.rect is a persistent, always-synced attribute, this
        method no longer needs to build a temporary Rect — it simply passes
        self.rect directly to collidelist(). The sync already happened in
        update(), so the rect is guaranteed fresh before this is called.

        Parameters
        ----------
        obstacles : list[pygame.Rect]
            All solid world Rects (world.all_rects from main.py).
        """
        if self.rect.collidelist(obstacles) != -1:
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
