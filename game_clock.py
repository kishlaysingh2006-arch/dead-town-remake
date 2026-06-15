"""
game_clock.py - Day / Night Cycle Manager
==========================================
This module owns all time-tracking logic for the day/night cycle.
It is deliberately separate from main.py so that:
  • main.py stays focused on the game loop scaffold.
  • The cycle rules (durations, alpha targets, transition speeds) live in
    one place and are easy to tune without reading the whole game loop.
  • The class can later be extended (e.g., zombie speed boost at night,
    weapon damage modifier at dawn) without touching unrelated code.

=============================================================================
CORE CONCEPT: State Machines
=============================================================================

A state machine is a system that can be in exactly ONE of a finite set of
states at any moment.  Rules define:
  • What happens while the system is in a given state.
  • What event causes a transition to a different state.

This is one of the most important patterns in game development.  Almost
every interactive system — enemy AI, animations, menus, game phases — is
modelled as a state machine under the hood.

Our day/night cycle has four states:

    DAY  ──(timer expires)──► DUSK  ──(fade complete)──► NIGHT
     ▲                                                      │
     └──(timer expires)── DAWN ◄──(fade complete)──────────┘

  DAY    Time is passing. darkness_alpha stays at 0. World is fully lit.
  DUSK   Day has ended. We fade darkness_alpha from 0 → MAX_ALPHA.
  NIGHT  Darkness is at full strength. Timer counts down.
  DAWN   Night has ended. We fade darkness_alpha from MAX_ALPHA → 0.

Why split "DAY" and "DUSK" into separate states?
-------------------------------------------------
A common beginner approach is to tie the alpha directly to a percentage
of the day timer:

    alpha = (time_elapsed / DAY_LENGTH) * MAX_ALPHA

This works but couples two separate concerns:
  • HOW LONG the day lasts (timer)
  • HOW DARK the night gets (alpha interpolation speed)

With separate states, you can tune each independently.  Want a longer day
but a faster fade to night?  Change DAY_LENGTH and FADE_SPEED separately
without touching each other.  They are orthogonal parameters.

=============================================================================
CORE CONCEPT: Linear Interpolation (lerp) for smooth transitions
=============================================================================

"Lerp" is short for Linear Interpolation.  Given:
  • a start value  (e.g., alpha = 0)
  • an end value   (e.g., alpha = 230)
  • a speed        (units per second)

We advance the current value toward the target by speed * dt each frame:

    current += speed * dt                  # if moving toward a higher value
    current = min(current, target)         # clamp so we don't overshoot

This produces a constant-rate transition that is entirely frame-rate
independent because speed is in "units per second" and dt is in seconds.

Alternative: percentage-based lerp (exponential smoothing):
    current += (target - current) * factor * dt

This produces a fast-then-slow "ease out" curve — the closer you get to
the target, the slower you move.  We use constant-rate lerp here because:
  1. It's simpler to reason about.
  2. The transition feels crisp and deliberate, like a real sunrise/sunset.
  3. The exact time to complete the transition is predictable:
       transition_time = MAX_ALPHA / FADE_SPEED  seconds.

=============================================================================
CORE CONCEPT: Why darkness_alpha lives here, not as a raw number in main.py
=============================================================================

We could do this in main.py:

    darkness_alpha = 0.0
    is_night = False
    day_timer = 0.0
    ...
    # 20+ lines of if/elif state logic scattered through the update loop

Instead, all of that state is encapsulated in GameClock.  main.py gets a
single clean interface:

    game_clock.update(dt)          # advance time — one call
    game_clock.darkness_alpha      # read the current alpha — one attribute
    game_clock.phase               # read 'DAY', 'DUSK', 'NIGHT', 'DAWN'

Encapsulation means: the internal implementation can change completely
(different states, different lerp curves, per-day difficulty scaling)
without any change to main.py's call site.  This is the "open/closed
principle" — open for extension, closed for modification.
"""

# ---------------------------------------------------------------------------
# Phase constants — string tags for the four cycle states.
# Using named strings (rather than integers 0/1/2/3) makes debug output and
# conditional checks self-documenting:
#   if game_clock.phase == PHASE_NIGHT:   ← intent is obvious
#   if game_clock.phase == 2:             ← reader must memorise the mapping
# ---------------------------------------------------------------------------
PHASE_DAY   = "DAY"
PHASE_DUSK  = "DUSK"
PHASE_NIGHT = "NIGHT"
PHASE_DAWN  = "DAWN"

# ---------------------------------------------------------------------------
# Cycle timing constants
# ---------------------------------------------------------------------------

# How long each fully-lit day lasts, in seconds.
# 10 s is short enough for rapid iteration during development.
# Set to 60-120 s for a real survival-game feel.
DAY_LENGTH   = 10.0   # seconds

# How long the full darkness of night lasts, in seconds.
NIGHT_LENGTH = 10.0   # seconds

# The maximum darkness opacity (0 = fully transparent, 255 = fully opaque).
# 230 keeps a very faint hint of visibility — pure 255 would be completely
# unplayable and would also hide the debug text.
MAX_ALPHA = 230

# How fast the darkness overlay fades in or out, in alpha-units per second.
# At 46 units/s, the full 0→230 transition takes exactly 5 seconds.
# Tune this independently of DAY_LENGTH / NIGHT_LENGTH.
FADE_SPEED = 46.0   # alpha units per second  (230 / 5 = 46)


class GameClock:
    """
    Tracks the day/night cycle and computes a darkness alpha value each frame.

    The cycle progresses through four states in order, then loops:

        DAY → DUSK → NIGHT → DAWN → DAY → ...

    Attributes (public, read-only from outside)
    -------------------------------------------
    phase : str
        Current cycle state. One of PHASE_DAY, PHASE_DUSK,
        PHASE_NIGHT, PHASE_DAWN.

    darkness_alpha : float
        Current opacity of the darkness overlay, in [0.0, MAX_ALPHA].
        0   = fully transparent (bright day).
        230 = nearly opaque (deep night).
        main.py uses this to set the alpha of a full-screen dark surface.

    timer : float
        Seconds elapsed in the current DAY or NIGHT phase.
        Resets to 0 when a timed phase ends.
        Not meaningful during DUSK or DAWN (fade phases have no fixed timer).
    """

    def __init__(self) -> None:
        # Start in DAY — the player always gets a few seconds to orient
        # themselves before the first nightfall.
        self.phase: str          = PHASE_DAY
        self.darkness_alpha: float = 0.0   # no darkness at startup
        self.timer: float        = 0.0    # seconds into the current phase

    # -----------------------------------------------------------------------
    def update(self, dt: float) -> None:
        """
        Advance the cycle by dt seconds.

        Called once per frame from the main game loop.  This method is the
        entire state machine — it reads self.phase, performs the appropriate
        action for that state, and triggers transitions when conditions are met.

        State machine logic summary:
            PHASE_DAY   → advance timer; when timer ≥ DAY_LENGTH → PHASE_DUSK
            PHASE_DUSK  → increase alpha; when alpha ≥ MAX_ALPHA  → PHASE_NIGHT
            PHASE_NIGHT → advance timer; when timer ≥ NIGHT_LENGTH→ PHASE_DAWN
            PHASE_DAWN  → decrease alpha; when alpha ≤ 0           → PHASE_DAY

        Parameters
        ----------
        dt : float
            Seconds elapsed since the last frame (from main.py's game loop).
        """

        if self.phase == PHASE_DAY:
            # ---------------------------------------------------------------
            # DAY state: count down until nightfall.
            # ---------------------------------------------------------------
            # alpha stays at 0 — world is fully lit, no overlay needed.
            # We advance the timer and check if the day has expired.
            self.timer += dt

            if self.timer >= DAY_LENGTH:
                # Day is over. Reset the timer (it will be reused for NIGHT)
                # and transition into the fade-to-dark phase.
                self.timer = 0.0
                self.phase = PHASE_DUSK

        elif self.phase == PHASE_DUSK:
            # ---------------------------------------------------------------
            # DUSK state: linearly increase darkness until fully dark.
            # ---------------------------------------------------------------
            # This is the constant-rate lerp described in the module docstring.
            # We add FADE_SPEED * dt each frame — frame-rate independent.
            #
            # Why no timer here?
            # The transition ends when alpha REACHES the target, not after a
            # fixed time. This means the transition duration is determined
            # by FADE_SPEED alone, not by an arbitrary timer limit.
            # Those two values are intentionally decoupled.
            self.darkness_alpha += FADE_SPEED * dt

            if self.darkness_alpha >= MAX_ALPHA:
                # Clamp to the exact target — without this, floating-point
                # accumulation could push alpha slightly above MAX_ALPHA
                # (e.g., 230.3), and the next comparison would still pass
                # even though the transition is visually complete.
                self.darkness_alpha = MAX_ALPHA
                self.phase = PHASE_NIGHT

        elif self.phase == PHASE_NIGHT:
            # ---------------------------------------------------------------
            # NIGHT state: count down until dawn.
            # ---------------------------------------------------------------
            # alpha stays clamped at MAX_ALPHA — world is darkest here.
            # Same timer pattern as DAY, but uses NIGHT_LENGTH.
            self.timer += dt

            if self.timer >= NIGHT_LENGTH:
                self.timer = 0.0
                self.phase = PHASE_DAWN

        elif self.phase == PHASE_DAWN:
            # ---------------------------------------------------------------
            # DAWN state: linearly decrease darkness until fully light.
            # ---------------------------------------------------------------
            # Mirror image of DUSK: subtract FADE_SPEED * dt each frame.
            self.darkness_alpha -= FADE_SPEED * dt

            if self.darkness_alpha <= 0.0:
                # Clamp to exactly 0 — without this, floating-point subtraction
                # could produce a tiny negative value (e.g., -0.2), leaving an
                # almost-imperceptible dark tint over the "day" world.
                self.darkness_alpha = 0.0
                self.phase = PHASE_DAY

    # -----------------------------------------------------------------------
    @property
    def is_night(self) -> bool:
        """
        Convenience property: True during NIGHT and DUSK/DAWN transitions.

        Useful for game logic that should activate at dusk and deactivate at
        dawn — for example, spawning extra zombies or reducing player speed.
        Checking `phase == PHASE_NIGHT` alone would miss the transition frames.
        """
        return self.phase in (PHASE_DUSK, PHASE_NIGHT, PHASE_DAWN)

    # -----------------------------------------------------------------------
    @property
    def phase_progress(self) -> float:
        """
        Returns how far through the CURRENT TIMED PHASE we are, as a value
        in [0.0, 1.0].

        Only meaningful during DAY and NIGHT (the timed phases).
        Returns 0.0 during DUSK and DAWN (fade phases have no fixed duration).

        Useful for future HUD elements like a circular day/night indicator
        that fills up as the day progresses.

        Example:
            0.0 → just entered the phase
            0.5 → halfway through
            1.0 → about to transition (timer ≈ phase_length)
        """
        if self.phase == PHASE_DAY:
            return min(self.timer / DAY_LENGTH, 1.0)
        if self.phase == PHASE_NIGHT:
            return min(self.timer / NIGHT_LENGTH, 1.0)
        return 0.0
