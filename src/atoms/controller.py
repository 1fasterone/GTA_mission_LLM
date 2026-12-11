"""Character controller atoms — per-tick input/movement primitive opcodes.

NOT goal-directed (MoveTo goes somewhere; Move applies velocity this frame).
These describe intended controller operations. Current controller micro runtime
is template-owned; it does not dispatch these opcodes each tick. Backend lowering
coverage is recorded by support_audit, separately from runtime acceptance.

Groups:
  LOCOMOTION  — Move, Rotate, Jump, Sprint, Crouch, Look, Ascend, Descend, Boost, Dash
  AIRCRAFT    — Pitch, RollPlane, Throttle
  SHOOTING    — Shoot, AimDownSights, Reload, CycleWeapon, ThrowGrenade, MeleeAttack
  FIGHTING    — PrimaryAttack, SecondaryAttack, Block, Dodge, Grab
  INTERACTION — Interact, UseItem, OpenInventory, OpenMap, Pause
  VEHICLE     — Brake, Nitro
"""

from .base import AtomDef, AtomParam

CONTROLLER_ATOMS: list[AtomDef] = [

    # ── LOCOMOTION ─────────────────────────────────────────────────────────────

    AtomDef(
        name="Move",
        category="controller",
        description="Apply directional velocity to the entity for one tick (WASD always).",
        duration="instant",
        side_effects=["position"],
        aliases=["move", "apply_velocity", "walk", "strafe"],
        engines=["unity"],
        params=[
            AtomParam(name="dir_x",  type="float", default=0.0, description="Horizontal direction (-1 to 1)"),
            AtomParam(name="dir_z",  type="float", default=1.0, description="Forward/back direction (-1 to 1)"),
            AtomParam(name="speed",  type="float", default=6.0, description="Units per second"),
        ],
    ),
    AtomDef(
        name="Rotate",
        category="controller",
        description="Apply a yaw rotation delta to the entity this tick.",
        duration="instant",
        side_effects=["rotation"],
        aliases=["rotate", "turn", "yaw"],
        engines=["unity"],
        params=[
            AtomParam(name="euler_y_delta", type="float", default=0.0,  description="Degrees to rotate around Y axis"),
            AtomParam(name="speed",         type="float", default=1.0,  description="Rotation speed multiplier"),
        ],
    ),
    AtomDef(
        name="Jump",
        category="controller",
        description="Apply an upward impulse force to the entity's Rigidbody (Space).",
        duration="instant",
        side_effects=["velocity"],
        aliases=["jump", "leap", "vault"],
        engines=["unity"],
        params=[
            AtomParam(name="force", type="float", default=8.0, description="Upward impulse magnitude"),
        ],
    ),
    AtomDef(
        name="Sprint",
        category="controller",
        description="Multiply move speed while held (LeftShift).",
        duration="until_complete",
        side_effects=["speed"],
        aliases=["sprint", "run", "dash_speed"],
        engines=["unity"],
        params=[
            AtomParam(name="multiplier", type="float", default=1.7, description="Speed multiplier when active"),
        ],
    ),
    AtomDef(
        name="Crouch",
        category="controller",
        description="Scale collider and move speed down while held (LeftCtrl).",
        duration="until_complete",
        side_effects=["scale", "collision_shape", "speed"],
        aliases=["crouch", "duck", "prone"],
        engines=["unity"],
        params=[
            AtomParam(name="height_scale", type="float", default=0.55, description="Collider height scale when crouched"),
            AtomParam(name="speed",        type="float", default=3.0,  description="Move speed while crouching"),
        ],
    ),
    AtomDef(
        name="Look",
        category="controller",
        description="Apply pitch and yaw look rotation from mouse/stick input.",
        duration="instant",
        side_effects=["rotation"],
        aliases=["look", "aim", "look_input", "mouse_look"],
        engines=["unity"],
        params=[
            AtomParam(name="sensitivity", type="float", default=2.0, description="Input sensitivity multiplier"),
        ],
    ),
    AtomDef(
        name="Ascend",
        category="controller",
        description="Move up along world Y — swimming/flying up (Space).",
        duration="instant",
        side_effects=["position"],
        aliases=["ascend", "rise", "fly_up", "swim_up"],
        engines=["unity"],
        params=[
            AtomParam(name="speed", type="float", default=4.0, description="Ascent speed in units/sec"),
        ],
    ),
    AtomDef(
        name="Descend",
        category="controller",
        description="Move down along world Y — swimming/flying down (LeftCtrl/C).",
        duration="instant",
        side_effects=["position"],
        aliases=["descend", "sink", "fly_down", "swim_down"],
        engines=["unity"],
        params=[
            AtomParam(name="speed", type="float", default=4.0, description="Descent speed in units/sec"),
        ],
    ),
    AtomDef(
        name="Boost",
        category="controller",
        description="Burst speed increase for a limited duration (Q or LeftShift).",
        duration="duration_param",
        side_effects=["speed", "vfx"],
        aliases=["boost", "turbo", "nitro_burst"],
        engines=["unity"],
        params=[
            AtomParam(name="multiplier", type="float", default=2.5, description="Speed multiplier during boost"),
            AtomParam(name="duration",   type="float", default=0.4, description="Burst duration in seconds"),
            AtomParam(name="cooldown",   type="float", default=2.0, description="Cooldown before next boost"),
        ],
    ),
    # R4 (S6): Dash dashes once through the Player's dash provider
    # (IDashProvider.TryDash, src/dash_provider.py), the same gate the Q key
    # calls, and a Health on the Player refuses hits while the dash's i-frames
    # run. The controller owns the dash's force, window, cooldown and i-frames
    # (dashForce, dashDuration, dashCooldown, dashIFrames), so the atom takes
    # no params: here they could only be ignored or become a second cooldown.
    # Its step lasts as long as the dash it started.
    AtomDef(
        name="Dash",
        category="controller",
        description=("Dash once in the move direction through the Player's dash provider "
                     "(the same gate as Q), so its Health refuses hits while the dash's "
                     "i-frames run; a refusal names its reason."),
        duration="until_complete",
        side_effects=["position", "invincibility"],
        aliases=["dash", "quick_step"],
        engines=["unity"],
        params=[],
    ),

    # ── AIRCRAFT ──────────────────────────────────────────────────────────────

    AtomDef(
        name="Pitch",
        category="controller",
        description="Rotate aircraft nose up/down around local X (W/S in flight mode).",
        duration="instant",
        side_effects=["rotation"],
        aliases=["pitch", "nose_up", "nose_down", "elevator"],
        engines=["unity"],
        params=[
            AtomParam(name="pitch_speed", type="float", default=60.0, description="Degrees/sec at full input"),
        ],
    ),
    AtomDef(
        name="RollPlane",
        category="controller",
        description="Bank/roll the aircraft around local Z (A/D in flight mode).",
        duration="instant",
        side_effects=["rotation"],
        aliases=["roll_plane", "bank", "aileron"],
        engines=["unity"],
        params=[
            AtomParam(name="roll_speed", type="float", default=90.0, description="Degrees/sec at full input"),
        ],
    ),
    AtomDef(
        name="Throttle",
        category="controller",
        description="Adjust engine throttle level (LeftShift=up, LeftCtrl=down, or scroll).",
        duration="instant",
        side_effects=["speed"],
        aliases=["throttle", "engine_power", "thrust"],
        engines=["unity"],
        params=[
            AtomParam(name="rate",       type="float", default=0.5,  description="Throttle change per second"),
            AtomParam(name="max_thrust", type="float", default=80.0, description="Max forward force (Newtons)"),
        ],
    ),

    # ── SHOOTING ──────────────────────────────────────────────────────────────

    # R3 (S5): Shoot fires through the Player's one firing provider
    # (IFiringProvider.TryFire, src/firing_provider.py), the gate the fire
    # input also calls. The weapon loadout (ControllerSchema.weapons) owns
    # fire_rate, magazine_size and shoot_range, so the atom takes no params:
    # a copy here could only be ignored or become a second owner.
    AtomDef(
        name="Shoot",
        category="controller",
        description=("Fire the Player's current weapon once through its firing provider "
                     "(the same gate as Mouse0 / RT); a refusal names its reason."),
        duration="instant",
        side_effects=["audio", "vfx", "damage", "ammo"],
        aliases=["shoot", "fire", "fire_weapon", "primary_fire"],
        engines=["unity"],
        params=[],
    ),
    AtomDef(
        name="AimDownSights",
        category="controller",
        description="Enter ADS, narrowing FOV and reducing sway (Mouse1 / LT).",
        duration="until_complete",
        side_effects=["camera", "speed"],
        aliases=["aim_down_sights", "ads", "zoom", "iron_sights"],
        engines=["unity"],
        params=[
            AtomParam(name="fov_multiplier",   type="float", default=0.6,  description="FOV scale while aiming"),
            AtomParam(name="speed_multiplier", type="float", default=0.55, description="Move speed scale while aiming"),
        ],
    ),
    # R4 (S6): Reload starts a reload through the same firing provider
    # (IFiringProvider.TryReload, src/firing_provider.py) the R key calls.
    # The weapon loadout owns reload_time and magazine_size, so the atom
    # takes no params, for the same reason Shoot takes none. The call returns
    # at once; the provider moves the rounds after the weapon's reload_time.
    AtomDef(
        name="Reload",
        category="controller",
        description=("Start reloading the Player's current weapon through its firing "
                     "provider (the same gate as R); a refusal names its reason."),
        duration="instant",
        side_effects=["ammo"],
        aliases=["reload", "refill", "reload_weapon"],
        engines=["unity"],
        params=[],
    ),
    # R4 (S6): CycleWeapon selects the Player's next weapon through the same
    # firing provider (IFiringProvider.TryCycleWeapon, src/firing_provider.py)
    # the scroll wheel calls. The weapon loadout (ControllerSchema.weapons) is
    # the one list of weapons, so the atom takes no params: a weapon_count
    # here could only be ignored or become a second owner.
    AtomDef(
        name="CycleWeapon",
        category="controller",
        description=("Switch the Player to the next weapon in its loadout through its "
                     "firing provider (the same gate as the scroll wheel); a refusal "
                     "names its reason."),
        duration="instant",
        side_effects=["weapon_slot"],
        aliases=["cycle_weapon", "switch_weapon", "next_weapon"],
        engines=["unity"],
        params=[],
    ),
    # R4 (S6): ThrowGrenade throws one of the Player's grenades through its
    # grenade provider (IGrenadeProvider.TryThrowGrenade,
    # src/grenade_provider.py), the same gate the G key calls. The controller
    # owns the grenade count and the throw force, so the atom takes no params:
    # a max_grenades here would be a second count, and a throw_force could only
    # be ignored.
    AtomDef(
        name="ThrowGrenade",
        category="controller",
        description=("Throw one of the Player's grenades through its grenade provider "
                     "(the same gate as G); a refusal names its reason."),
        duration="instant",
        side_effects=["projectile", "vfx"],
        aliases=["throw_grenade", "grenade", "frag", "lob"],
        engines=["unity"],
        params=[],
    ),
    # R4 (S6): MeleeAttack swings once through the Player's melee provider
    # (IMeleeProvider.TryMeleeAttack, src/melee_provider.py), the same gate the
    # V key calls. The controller owns the melee damage, range and cooldown, so
    # the atom takes no params: a damage, range or cooldown here could only be
    # ignored or become a second cooldown. The swing is instant; the duration
    # the old entry declared had no param behind it.
    AtomDef(
        name="MeleeAttack",
        category="controller",
        description=("Swing once at the nearest damage receiver in reach through the "
                     "Player's melee provider (the same gate as V); a refusal names "
                     "its reason."),
        duration="instant",
        side_effects=["damage", "animation"],
        aliases=["melee_attack", "butt_stroke", "whip"],
        engines=["unity"],
        params=[],
    ),

    # ── FIGHTING ──────────────────────────────────────────────────────────────

    # R4 (S6): PrimaryAttack punches once through the Player's primary-attack
    # provider (IPrimaryAttackProvider.TryPrimaryAttack,
    # src/primary_attack_provider.py), the same gate the J key calls. The
    # controller owns the punch's damage, range and cooldown, so the atom takes
    # no params: a damage, range or cooldown here could only be ignored or
    # become a second cooldown. The punch is instant; the duration the old
    # entry declared had no param behind it.
    AtomDef(
        name="PrimaryAttack",
        category="controller",
        description=("Punch once at the nearest damage receiver in reach through the "
                     "Player's primary-attack provider (the same gate as J); a refusal "
                     "names its reason."),
        duration="instant",
        side_effects=["damage", "animation"],
        aliases=["primary_attack", "punch", "light_attack", "jab"],
        engines=["unity"],
        params=[],
    ),
    # R4 (S6): SecondaryAttack kicks once through the Player's secondary-attack
    # provider (ISecondaryAttackProvider.TrySecondaryAttack,
    # src/secondary_attack_provider.py), the same gate the K key calls. The
    # controller owns the kick's damage, range and cooldown, so the atom takes
    # no params: a damage, range or cooldown here could only be ignored or
    # become a second cooldown. The kick is instant; the duration the old
    # entry declared had no param behind it.
    AtomDef(
        name="SecondaryAttack",
        category="controller",
        description=("Kick once at the nearest damage receiver in reach through the "
                     "Player's secondary-attack provider (the same gate as K); a refusal "
                     "names its reason."),
        duration="instant",
        side_effects=["damage", "animation"],
        aliases=["secondary_attack", "kick", "heavy_attack", "roundhouse"],
        engines=["unity"],
        params=[],
    ),
    # R4 (S6): Block raises the Player's guard through its block provider
    # (IBlockProvider.TryBlock, src/block_provider.py), the same gate the held
    # R key calls, and a Health on the Player reads that guard before it
    # applies a hit. The controller owns how much the guard absorbs
    # (blockReduction), so damage_reduction is retired: here it could only be
    # ignored or become a second fraction. An atom cannot hold a key, so it
    # holds the guard for `duration` seconds and its step lasts as long.
    AtomDef(
        name="Block",
        category="controller",
        description=("Raise the Player's guard for `duration` seconds through its block "
                     "provider (the same gate as holding R), so its Health absorbs the "
                     "guard's fraction of each hit; a refusal names its reason."),
        duration="duration_param",
        side_effects=["damage_reduction"],
        aliases=["block", "guard", "parry", "defend"],
        engines=["unity"],
        params=[
            AtomParam(name="duration", type="float", default=1.0,
                      description="Seconds the guard is held (0: through the next frame)"),
        ],
    ),
    # R4 (S6): Dodge dodges once through the Player's dodge provider
    # (IDodgeProvider.TryDodge, src/dodge_provider.py), the same gate the Q key
    # calls, and a Health on the Player refuses hits while the dodge's
    # i-frames run. The controller owns the dodge's force, window, cooldown
    # and i-frames (dashForce, dashDuration, dashCooldown, dashIFrames), so the
    # atom takes no params: here they could only be ignored or become a second
    # cooldown. Its step lasts as long as the dodge it started.
    AtomDef(
        name="Dodge",
        category="controller",
        description=("Dodge once in the move direction through the Player's dodge provider "
                     "(the same gate as Q), so its Health refuses hits while the dodge's "
                     "i-frames run; a refusal names its reason."),
        duration="until_complete",
        side_effects=["position", "invincibility"],
        aliases=["dodge", "evade", "sidestep", "roll_evade"],
        engines=["unity"],
        params=[],
    ),
    AtomDef(
        name="Grab",
        category="controller",
        description="Attempt to grapple or grab a nearby opponent (G).",
        duration="duration_param",
        side_effects=["constraint", "animation"],
        aliases=["grab", "grapple", "throw_opponent", "suplex"],
        engines=["unity"],
        params=[
            AtomParam(name="range",    type="float", default=1.5, description="Grab range in meters"),
            AtomParam(name="cooldown", type="float", default=2.0, description="Cooldown in seconds"),
        ],
    ),

    # ── INTERACTION ───────────────────────────────────────────────────────────

    AtomDef(
        name="Interact",
        category="controller",
        description="Raycast for nearby interactable objects and call Interact() via SendMessage (E or F).",
        duration="instant",
        side_effects=["world_state"],
        aliases=["interact", "use", "pick_up", "talk", "activate"],
        engines=["unity"],
        params=[
            AtomParam(name="range", type="float", default=2.5, description="Interaction sphere radius in meters"),
        ],
    ),
    AtomDef(
        name="UseItem",
        category="controller",
        description="Consume or activate the selected inventory item (Q or X).",
        duration="instant",
        side_effects=["inventory", "vfx"],
        aliases=["use_item", "consume", "activate_item"],
        engines=["unity"],
        params=[],
    ),
    AtomDef(
        name="OpenInventory",
        category="controller",
        description="Toggle the inventory panel via UnityEvent (Tab or I).",
        duration="instant",
        side_effects=["ui"],
        aliases=["open_inventory", "toggle_inventory", "inventory_panel"],
        engines=["unity"],
        params=[],
    ),
    AtomDef(
        name="OpenMap",
        category="controller",
        description="Toggle the in-game map overlay via UnityEvent (M).",
        duration="instant",
        side_effects=["ui"],
        aliases=["open_map", "toggle_map", "minimap"],
        engines=["unity"],
        params=[],
    ),
    AtomDef(
        name="Pause",
        category="controller",
        description="Freeze Time.timeScale and fire OnPauseToggle UnityEvent (Escape).",
        duration="instant",
        side_effects=["time", "ui"],
        aliases=["pause", "toggle_pause", "esc_menu"],
        engines=["unity"],
        params=[],
    ),

    # ── VEHICLE EXTRAS ────────────────────────────────────────────────────────

    AtomDef(
        name="Brake",
        category="controller",
        description="Apply dedicated brake torque to all wheels, independent of throttle (B or S).",
        duration="until_complete",
        side_effects=["velocity"],
        aliases=["brake", "foot_brake", "decelerate"],
        engines=["unity"],
        params=[
            AtomParam(name="torque", type="float", default=3000.0, description="Brake torque per wheel"),
        ],
    ),
    AtomDef(
        name="Nitro",
        category="controller",
        description="Timed NOS burst that multiplies motor torque (N).",
        duration="duration_param",
        side_effects=["speed", "vfx"],
        aliases=["nitro", "nos", "nitrous"],
        engines=["unity"],
        params=[
            AtomParam(name="multiplier", type="float", default=2.0,  description="Torque multiplier during nitro"),
            AtomParam(name="duration",   type="float", default=3.0,  description="Burst duration in seconds"),
            AtomParam(name="cooldown",   type="float", default=10.0, description="Recharge time in seconds"),
        ],
    ),
]
